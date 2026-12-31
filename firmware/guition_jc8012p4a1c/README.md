# Moybyte on the Guition JC8012P4A1C (ESP32-P4 + ESP32-C6, 10.1")

The fifth build target and the **second ESP32-P4 board** (brought up
2026-09-06): a 10.1" 800×1280 IPS panel (JD9365, 2-lane MIPI-DSI) with a
Silead GSL3680 capacitive touch, an ESP32-P4NRW32 (400MHz dual-core RISC-V,
32MB PSRAM, 16MB flash) and an ESP32-C6-MINI-1U for WiFi 6 / BLE over
ESP-Hosted SDIO. Mainline MicroPython v1.28.0 (`ESP32_GENERIC_P4`, C6 WiFi
variant baked into `boards/MOYBYTE_GUITION_P4`) + our native modules via
`USER_C_MODULES` — the Waveshare 7B's build, on the same silicon.

**This port is a VARIANT of the Waveshare P4's**, and what it added to the tree
is mostly what it took OUT of that board's directory: the P4-silicon C modules
became the shared `native/p4/` tier (`moy_dsi` parameterized by a panel
define, `moy_ppa`, `moy_c6`), the DSI compositor became shared
(the kernel's `native/moy_glass` since sprint 3's glass pass), the PPA system
canvas `device/p4_canvas.py`, and the
P4 silicon patch moved to `patches/p4_*.patch` behind a shared build-lib
function. This directory owns what this glass decides: the panel define, the
backlight, the touch driver + its firmware, and the desk either way up.
`docs/board_port_guide.md` is the walk a port takes; `docs/board_ports_2026-08.md`
records this port's Phase C promotions.

**Support level: beta, permanently (owner, 2026-11-01).** The glass scans
portrait, so a landscape console pays a rotation every frame, and
everything runs a little slower that way than on the Waveshare P4. That makes it
a poor general console, but a good board for a single fullscreen app, such
as a Home Assistant panel.

## What this glass decided (read before touching the board)

- **Settings' Screen holds it LANDSCAPE, 1280×800, or upright, 800×1280**
  (board.toml's `[panel] orientations`), at the next start; landscape is the
  default (owner, 2026-09-06). The glass scans PORTRAIT, so upright the
  console draws straight into the scan buffers (`moy_glass.DsiCompositor`, the
  Waveshare's) and pays no rotation.
  Landscape it does: the P4's DSI scans the PSRAM
  framebuffer continuously — there is no per-frame flush to fold a rotation
  into — so the rotation is the compositor's: the kernel's
  `moy_glass.RotatedCompositor` (`native/moy_glass/moy_present_rot.c`) paints a persistent 1280×800 landscape buffer and
  rotates it onto the panel with the PPA. Two costs, and the design is about
  paying the small one as often as possible:
  - a FULL frame (any chrome paint) is a whole-buffer rotate, 2MB in and 2MB
    out over the PSRAM the DSI is reading at ~123MB/s — the measured cost is
    in the section below. An idle desk paints nothing and pays nothing.
  - a QUIET game frame — the game composite was the frame's only write, which
    the canvas's draw gates can tell (rect/rectb/print/pix are gated; a play
    frame moves none of them — measured over 34 frames) — is ONE PPA op: the
    320×240 game canvas scaled AND rotated straight into the scan buffer,
    plus any bar strip whose pixels moved since it was last presented,
    rotated from the paint buffer. The strips are a rect list the shell
    publishes on relayout (`BarLayer.publish_strips`), and every repaint
    that changes one says so (`strip_moved`: a bar re-render, a chip, the
    clock); a still strip is not rotated, so a play frame under still bars
    rotates the game alone. Both the windowed player and fullscreen play take it,
    and a compiled cart's direct-colour frame takes it from the GDMA
    snapshot of the cart's memory (`P4SystemCanvas.present_frame`); crisp
    pixels, which apply to the palette-based frames alone (bilinear PPA
    declined), composite into the paint buffer first and rotate the rect
    from there.
  - a DAMAGE frame (2026-09-08) — the WM painted and DESCRIBED what: a
    drag's gesture union, the window a scroll or a keystroke re-rendered
    (`WindowedWM._hand_damage` → the root canvas's `note_damage`, which only
    this compositor exposes), or the fullscreen home's shelf drag (its band,
    `FullscreenStackWM.hand_content_damage`) — rotates those landscape rects
    from the paint buffer plus the moved bar strips. The paint buffer is one persistent picture,
    so what the frame changed is exactly what the WM wrote, the same trust
    the WM's own backdrop restore places in its union. A frame the WM cannot
    describe (a window opening, a theme change, a toast in the stack, a
    visible cursor) notes nothing and pays the full rotate; a description
    dearer than 60% of the frame is declined for one.
  **A big paint-buffer block rotates through internal SRAM, off the CPU**
  (2026-09-09, `moy_ppa.rotate_bounce`): the SRM engine reads PSRAM at
  ~40MB/s and internal SRAM at about four times that, while it writes PSRAM
  at ~140MB/s, so a damage frame's window rect was engine-bound — the desk
  waited on the rotate, not on its own draw. A worker task on the second
  core has the AXI GDMA copy the block's rows, full width, into one of two
  40KB SRAM bands while the engine rotates the previous band from the other;
  the calling frame pays one cache writeback of the rows and an enqueue, and
  the job's transactions are counted as submitted at enqueue so the
  compositor's fences see them. Three things this had to learn on glass: a
  copy done by the CPU inside the call made the frame SLOWER (the engine's
  time used to overlap the next frame's draw); the worker's wake-up is a
  binary semaphore, because a counting one banked completions and every
  wait returned at once; and the last band is never a sliver — a 7-row tail
  (a 7px-wide rotated block) never completed in the engine and wedged every
  transaction behind it, so the last band overlaps the previous one instead.
  Full rows because the engine loses transactions on a block narrower than
  its band, and the rows outside the block are current too (the WM repaints
  every change into both paint buffers before partial frames resume).
  `RotatedCompositor.BOUNCE_MIN_PX` is where a plain rotate stops hiding
  behind the next frame's draw: a 512×480 window scroll stays plain (18ms a
  frame; bounced it was 25), the 1120×720 picker bounces (44 → 21ms), a
  full frame 47 → 25. The game rect is the scale+rotate from its own canvas
  and is not bounced. A pipeline that keeps stalling retires itself for the
  session (`moy_ppa.rotate_bounce_stats()` over the dev channel carries its
  meters: pending jobs, CPU-copied bands, the four wait timeouts, the STALL
  count that retires it, flagged completions, the two band flags — read the
  stalls, because a retired pipeline and a picture that never qualified both
  answer −1).
  **A rotate whose last transfer unit is smaller than the 2D-DMA FIFO skips
  the SRM's macro-block reorder** (`patches/p4_ppa_srm_mb_order_bypass.patch`,
  both P4 boards, 2026-11-01): with the reorder on, such a rotate deadlocks
  the engine against the RX FIFO — the TX channel has delivered every input
  byte, the RX FIFO sits full, no EOF ever comes — and every later PPA
  transaction queues behind it: the 500ms present-fence timeouts and the
  watchdog reset after them, on the desk carousel's key rows. The wedged
  rotate caught on glass was a 1280×258 block turned 270°: its last unit
  across the OUTPUT is 2 pixels wide, so ESP-IDF's own DIG-734 test
  (release/v5.5, which measures the input block only) passes it, and the
  patch measures the turned block too. The bypass is per rotate, not
  always on, because it costs the engine time on every rotate that takes it.
  A frame's quietness is the canvas's word (`P4SystemCanvas._gates_unchanged`):
  the two native gate counters plus the surface's own CLEAR count, because a
  `cls` is the one whole-surface write the gates cannot see (moy_ppa.fill on
  the PPA, a direct moy_gfx.fill on the CPU) and the PLAY world's letterbox
  is one — invisible, the bezel frame read as quiet, only the game rect
  reached the scan buffers, and the two of them kept different Library
  pixels behind a fullscreen game (owner, 2026-09-09).
  Ping-pong scan buffers make rect frames dangerous — the buffer a rect lands
  in was last shown two frames ago — so each buffer keeps a STALE list of the
  portrait rects it has missed and is brought current before a rect frame is
  rotated into it: a stale rect this frame's rects do not cover is either
  copied 1:1 from the buffer on glass or, when growing one of the frame's
  paint-buffer rects to swallow it moves fewer pixels than the copy, rotated
  as part of that rect (a drag's union moves a few px a frame, so the grown
  rect is a few px larger and the window-sized copy is gone). A buffer that
  missed a full frame gets a full rotate. `tests/test_p4_display.py` pins the
  bookkeeping. **The quiet game frame is ASYNC**: its ops are queued (stale
  copies, the strip, a 1:1 copy of the game canvas into a scratch, the
  scale+rotate from the scratch) and the show waits for the next present,
  which fences everything but the scale+rotate (`moy_ppa.wait(1)`) before
  the cart's tick can write the game canvas; the rotate then overlaps the
  whole next frame. Full and damage frames stay blocking — their source is
  the paint buffer the WM writes next. `RETAINED_FRAMES` on the root is 1
  (the paint buffer persists), which the WM floors to its conservative 2.
  **Which way is up is ONE knob**: `MOY_KERNEL_PANEL_ROT` in
  `mpconfigboard.h` (the default 270, or 90, the PPA's counter-clockwise),
  live for a session as `py comp.set_angle(90)` over the dev channel — the
  board's own way up drives the panel UNMIRRORED (`MOY_DSI_MIRROR_XY=0`), and
  Settings' Screen the other way up (board.toml's `[panel] flips`) mirrors both
  axes in the panel (MADCTL), upright and landscape alike, at no cost a frame;
  `moy_dsi.mirrored()` says which it was told. Upright is `MOY_KERNEL_PANEL_ROT_TURNED`, 0 here
  (`native/moy_kernel/moy_screen.h`). **270 is up on the
  desk** (owner, 2026-09-06: the first build's 90 came up flipped).
- **The GSL3680 is RAM-LOADED**: it has no flash, so the kernel's driver
  (`native/moy_input/moy_touchdev.c`) streams the vendor firmware
  (`boards/MOYBYTE_GUITION_P4/gsl_fw_jc8012.c`, the vendor's 4587 records
  transcribed by `tools/gen_gsl_fw.py` as 139 pages, deflated in the image and
  inflated by the image's uzlib for the bring-up) into it over I2C after every
  reset, before it reports anything; the upload's time is in #224.
  The bring-up sequence is the vendor's factory driver's, cross-checked
  against Linux's `silead.c`; the chip answers `0x5A5A5A5A` at register 0xB0
  once its firmware runs (glass-confirmed). **The shutdown line (RST, GPIO22)
  is pulsed before the first write**, as `silead.c`'s power toggle and the
  Android driver's `init_chip` do, and the clear writes the touch-count
  register 0x80: from 2026-10-05 to 10-20 the chip sat WEDGED across every
  warm restart — every write acknowledged, the whole firmware uploaded, 0xB0
  answering 0 — under a sequence that spoke to it before resetting it and
  cleared 0x88 instead; the first bring-up that pulsed first brought it back.
  A bring-up whose signature is wrong runs once more (`MOY_GSL_TRIES`), and
  what each saw is on the driver: `py (touch.gsl_sig, touch.gsl_tries,
  touch.gsl_werr, touch.gsl_ms)` over the dev channel, the smoke's first
  line, and `test_the_pointer_is_the_gsl3680`'s failure. Silead's GPL host
  algorithm (`gsl_point_id.c`, which the vendor demo runs every report
  through) is deliberately NOT carried: raw register 0x80 gives one finger's
  position, which is all a console pointer needs, and the one part of it a
  pointer misses, the edge stretch its panel configuration
  (`gsl_config_data_id`) sets, is the touch body's own EDGES stage
  (`native/moy_input/moy_touch.h`).
- **Touch reaches every edge (2026-12-05).** The controller reports
  LANDSCAPE, aligned with the landscape desk as mounted (270), no swap and no
  flips (upright the touch body turns the mapped point), in its sensor's space: 26 × 14 electrodes of 64 counts, 1664 × 896.
  A finger's centroid cannot reach the sensor's edge, so a finger against
  the bezel reads ~17 counts in at the top, ~20 at the left, ~22 at the
  right and ~13 at the bottom, and a linear map leaves the glass's outer
  pixels and its corners out of reach (the 2026-09-06 fit missed presses
  40 px from the top and bottom edges by 25–34 px). Each edge's bands
  (board.toml `[profile.touch]`'s `edges`) stretch those counts back out, anchored on two
  measurements: the bezel slide lands on the glass's last pixel, and a
  press 40 px in lands where it was aimed (eighteen held targets give the
  linear stage, its `raw_*`). The bottom is the sensor's weak
  edge: its last 40 px are ~8 counts, so a count of jitter there is ~5 px,
  and a finger held in a bottom corner reads as a press 40 px in does: the
  corner holds land at (5, 3), (1276, 6), (1278, 775) and (3, 780).
  `tests/test_touch_mapping.py` pins the targets, the reach and the corners. The knobs
  are live (`py touch.edges`, `touch.raw_y0` over the dev channel), and a
  raw point is `touch.raw`. **The 2026-09-06 session found the bug behind "the
  touch feels inaccurate": the chip raises bit 14 of the raw Y on some
  packets, the vendor's decoder never masked it (Linux's does), and every
  such packet threw the pointer to the bottom edge.** The driver masks both
  axes to 12 bits; `tests/test_gsl3680.py` pins the flagged packet. Turning
  the landscape desk the other way up (90) means both flips go True.
- **Backlight is GPIO23, ACTIVE-HIGH** (the Waveshare's is GPIO32 active-low —
  the one fact the two boards' display modules differ on), the
  `MOY_DSI_BL_*` defines in `mpconfigboard.cmake` that `moy_dsi.backlight`
  and the kernel's recovery floor drive. It is an LEDC PWM channel at the
  kernel's level, as the vendor BSP drives it (`native/moy_glass/moy_light_ledc.h`):
  Settings' Brightness and the idle ladder's dim rung.
- **Serial is the P4's own USB-Serial/JTAG** (`303a:1001`, no CH343): the
  S3 boards' rules apply, not the Waveshare's — open with DTR/RTS ASSERTED,
  never pulse a reset under an open handle (`attach_only` in `board.toml`),
  and the USB id is shared with the T-Deck, the Guition S3 and the Zero, so
  the harness settles identity by asking `_ota_build.BOARD`. Flashing needs
  no BOOT button: esptool's default reset drove `chip_id`, a full 16MB
  `read_flash` and every `write_flash` first try.
- **16MB flash, not 32**: one 8.5 MiB app slot beside the installer in
  `factory` (#385, `native/moy_installer`), the table at 0x10000 and otadata
  at 0x1D000, then the 128 KiB coredump partition (a panic's ESP-IDF core
  dump, `tools/coredump.py`) and the pmem log's partition
  (`native/moy_store/moy_plog.h`), which leaves the tail from 0xA20000
  (5.875 MiB) for the auto-built VFS, the store's fallback without a card.
  The partition CSV says why. The build prints the app slot headroom and the
  installer's; nothing else about them is current.

## Build / flash

```bash
make firmware-build-guition-p4                       # -> dist/guition_p4/moybyte_guition_p4.bin
make firmware-flash-guition-p4 PORT=/dev/ttyACM4     # esptool @0x2000, otadata erased first
make firmware-monitor-guition-p4 PORT=/dev/ttyACM4   # miniterm @115200
MOYBYTE_GLASS_BOARD=guition_p4 MOYBYTE_GLASS_PORT=/dev/ttyACM4 .venv/bin/python -m pytest tests/glass -v
```

`build.sh` runs in the board image (`tools/ci_image/board.sh`), clones its
own MicroPython v1.28.0 into `.build/` (natively, `MOYBYTE_BUILD_NATIVE=1`,
it also reuses the Waveshare's ESP-IDF checkout, or clones its own), applies
the same patch ladder (the `p4_*` patch through the shared
lib, the ESP-Hosted 2.12.12 bump, REPR_C, native-code-free, the GC split
reserve), stages the shared modules + the `native/p4` tier per `board.toml`,
and builds `BOARD_DIR=boards/MOYBYTE_GUITION_P4`. The factory image (Guition's
xiaozhi assistant) is backed up locally at
`dist/guition_p4/factory_full_16MB_backup.bin` (gitignored; the vendor's own
copy is in the demo repo below) — restore with `write_flash 0 <file>`.

## Bring-up smokes (self-terminating, from the REPL)

```python
import moybyte_shell as s; s.MODE = "panel"; s.main()   # DSI bars, quadrants, fill timing
import guition_p4_smoke as g; g.touch()                # fw upload + 15s of samples
import moy_runtime; moy_runtime.run_touch_calibrate()  # corner targets, live knobs (body: device/p4_desktop.py)
import moy_runtime; moy_runtime.run_ppa_smoke()        # PPA vs CPU composite A/B
```

Ctrl-C in the desktop drops to the REPL (the USB-Serial/JTAG stays alive under
the loop, like the S3 boards); the dev channel is the shared one
(`state`/`tap`/`swipe`/`run`/`py`/`bl`/`power`… — `runtime/boot/dev_channel.py`)
plus the P4 extras `bt`/`union`/`cache`.

## What's here

- `board.toml` — the declaration: `[native.shared]` + **`[native.p4]`** (the
  silicon tier, a second native source — `tools/board_config.py
  native_sources`), the device allowlist (adds `p4_canvas`), `[flash]`/`[serial]`
  with the USB-Serial/JTAG facts.
- `boards/MOYBYTE_GUITION_P4/` — `mpconfigboard.cmake` (the C6_WIFI fragments,
  `MOY_DSI_PANEL_JD9365=1`, `MOY_DSI_MIRROR_XY=0`, the touch firmware as a
  board source), `mpconfigboard.h` (the touch's pins and knobs,
  `MOY_INPUT_TOUCH_*`), `gsl_fw_jc8012.c` (the touch firmware — generated,
  but checked in: it is a panel fact),
  `sdkconfig.board` (the Waveshare's levers carried over: PSRAM 200MHz, L2
  256KB, DSI ISR in IRAM, hosted mempool in PSRAM, the WIFI_RMT set, rollback;
  16MB flash + this board's partition CSV), `partitions-moybyte-guition-p4.csv`.
- `modules/` (tracked): `boot.py`/`main.py`/`moybyte_shell.py` (the Guition
  S3's MODE-string shell), `guition_p4_smoke.py`, `moy_runtime.py` (`run_desktop` — this
  glass's arguments to `device/p4_desktop.py`, the P4 tier's body over the
  shared boot spine `device/desktop_spine.py`). Everything else in `modules/` is
  staged at build and gitignored.
- `native/micropython.cmake` — includes only the generated `.staged/` list;
  this board authors no C.

## Board map (factory demo sources + vendor BSP + the ESPHome community profile)

| what | where |
|---|---|
| Panel | JD9365, 800×1280 portrait, 2-lane DSI @ 1500Mbps, DPI 60MHz, hsync 20/20/40 (pw/bp/fp), vsync 4/8/20; LCD reset **GPIO27**; DSI PHY = LDO channel 3 @ 2.5V |
| Backlight | **GPIO23, active-high** (LEDC-capable) |
| Touch | GSL3680 @ **0x40** on I2C0 **SDA=7 / SCL=8** (400kHz), **RST=22, INT=21** (INT held low through reset selects the address) |
| C6 (WiFi/BLE) | ESP-Hosted SDIO: CLK18 CMD19 D0–D3 = 14–17, reset **GPIO54** — the Waveshare's wiring pin for pin |
| Audio | ES8311 codec on the touch I2C bus, its own ADC reading the one analog microphone (`5-Schematic/7_CODEC.png`; the net names say ES7210, and there is none: 0x40 is the touch); I2S MCLK13 BCLK12 LRCLK10 DOUT9 DIN11; PA enable **GPIO20** (Waveshare: 53). Wired, with the Waveshare's driver (#82): the codec answers and the stream runs with 0 underruns, but our unit has no speaker fitted, so nobody has heard it |
| TF card | SDMMC slot 0: CLK43 CMD44 D0–D3 = 39–42, powered from **LDO channel 4** (the vendor BSP) — the Waveshare's arrangement. **A card that mounts is the console's cart store** (FAT32 or exFAT; the Waveshare README's SD bullets are the authority: LDO4 poke, `/sd/moybyte/`, the fallback) |
| Camera | MIPI-CSI socket (OV02C10 in the vendor kit); not populated on the owner's unit as far as the port knows; the image carries no camera driver, so `moybyte.camera` is None |
| USB | Three USB-C connectors (`5-Schematic/6_USB.png`): **USB2** "Full Speed USB" on GPIO24/25, the P4's USB-Serial/JTAG (`303a:1001`), the console and the flasher; **USB3** "High speed USB" on the P4's dedicated HS pads, the OTG host (`native/moy_usb/moy_usb.h`: the `usb` device API and the console's own USB keyboards, mice and pads (`docs/controllers.md`), TinyUSB's device off, `MICROPY_HW_ENABLE_USBDEV` 0); **USB1** "USB-TTL", a CH340C on UART0 (37/38) with the auto-reset transistors, which no tool here uses. All three are sinks to a Type-C cable (5.1 kΩ on CC1 and CC2) whose VBUS is wired straight to `USB5V_IN`, the board's 5 V input before the IP5306: no switch and no GPIO, so the host port's VBUS is whatever powers the board, and a USB-A device needs only a C-to-A adapter. The full-speed OTG controller's own PHY (1, pads 26/27) has no connector (27 is the panel's reset); it reaches USB2 only by swapping PHYs with the USB-Serial/JTAG, which takes this board's console and flasher off USB2, and ESP-IDF v5.5's bundled host runs one root port at a time (the Waveshare README's USB section has both), so USB3 is the one host port, and one device on it is what works (2026-11-30): a wired keyboard and a wireless mouse's receiver each typed, pointed, clicked, scrolled and came back after a replug, while a powered USB 3.0 hub (LC-Power LC-HUB-U3-4-C) reports a phantom device on every port and enables none (`moy_usb.h`, THE BUS) |
| Factory firmware | `JC8012P4A1C_I_W_Y_xiaozhi2.0.4.bin` (P4) + `JC-C6-slave_v2.3.2.bin` / `JC8012P4A1_C6.bin` (C6) in the vendor's demo repo; the C6 section says which ran here |

Sources: Guition's demo zip (mirrored at
<https://github.com/DevinWatson/10.1-inch-ESP32P4-Xiaozhi-ESP32-C6-JC8012P4A1C_I_W_Y> —
`pins_config.h`, `jd9365_lcd.cpp`, `esp_lcd_gsl3680.c/.h`, the
`esp32_p4_function_ev_board` BSP with the SD/LDO4 and codec pins, and the
schematic PNGs under `5-Schematic/`), plus the ESPHome community's board
profile (<https://community.home-assistant.io/t/jc8012p4a1-guition-esp32-p4-esp32-c6/939971>)
for the C6/audio pins, which agree with the BSP.

## Free pins

What the map above leaves unassigned is the `lease` row of this board's
`[hardware]`: GPIO0, GPIO1, GPIO2, GPIO3, GPIO4, GPIO5, GPIO6, GPIO28,
GPIO29, GPIO30, GPIO31, GPIO32, GPIO33, GPIO45, GPIO46, GPIO47, GPIO48,
GPIO49, GPIO50, GPIO51, GPIO52 and GPIO53. The strapping pins 34–38 (UART0's
37/38 among them) and the USB pads 24–26 are never leased; 27 is the panel's
reset.

Its `uart1` (47, 48) and `spi2` (49, 50, 51) rows ride that one, with the
Waveshare P4's default pins (`firmware/esp32_p4_wifi6_touch_lcd_7b/README.md`,
Free pins).

## Hardware-confirmed at bring-up (2026-09-06, hands-off)

- JD9365 init through the shared `moy_dsi`: **298ms**, three framebuffers,
  **0 DSI underruns** through hardware bars, a framebuffer show and a full
  desktop boot — PSRAM at 200MHz holds the 800×1280@60Hz scan-out (~123MB/s,
  more than the Waveshare's 104). A full-screen native `moy_gfx.fill` is
  ~16.6ms (2MB).
- GSL3680: firmware upload 1.34s, `0xB0 == 5A5A5A5A`, clean polling. Axes
  uncalibrated (above).
- **The rotation, measured** (the compositor's `rotate_stats()` meters, read
  over the dev channel after a tour with a running cart; 2026-09-06): a
  FULL-frame rotate is **~48ms** (4MB of PSRAM traffic against the DSI's own
  ~123MB/s read — chrome, drags and scrolls move at ~20fps); a QUIET game
  frame is **~11ms** (Star Catcher fullscreen, 960×720 output: the one-op
  scale+rotate of the game canvas plus the bar strip) — 358 of them against
  58 full frames over the tour, 0 stale-rect copies, 0 PPA timeouts, 0 DSI
  underruns. An idle desk rotates nothing. Those were the blocking-rotate
  numbers; the async quiet frame and the WM's damage frames (2026-09-08)
  moved every one of them, and the current figures live in **#220** — the
  compositor's `damage_stats()` / `async_stats()` over the dev channel are
  how they are read.
- **Layer memory is owned, not collected.** A root-canvas layer (a window's
  content buffer, the drag backdrop, a bar strip) lives in heap_caps PSRAM
  outside the gc heap, and the WM / bar release it (`DeviceCanvas.release`)
  when the window dies, a resize rebuilds it, or a strip is evicted. Until
  2026-09-09 nothing did: every Library → CHANGE → home round leaked ~3.6MB
  (15.9MB of PSRAM free at boot, 0.8MB after four rounds), after which every
  later layer fell back onto the gc heap, where its pixels were scanned by
  every collect — a collect had grown from ~80ms fresh to 430-620ms, and the
  exit diag's largest-block probe (about twelve of those) made the PLAY tap
  five seconds. `esp32.idf_heap_info` over the dev channel is how the PSRAM
  free is read; it must not drift across rounds.
- The console: 36 carts seeded on first boot, PPA registered, Lua runtime on,
  the desktop under `WindowedWM` at 1280×800 landscape; the first frame lands ~300ms
  after the desktop is built. **On-glass suite 18/18**
  (the board's suite then: state, landscape canvas on portrait glass,
  the rect-rotate fast path under a running game, GSL3680 up,
  PPA live, settings window, picker, a Python cart and a Lua cart run and
  exit, idle blank + wake, PERF lines, 0 underruns after the tour).
- **WiFi/BLE run on Guition's ESP-Hosted 2.3.2 slave** (`JC-C6-slave_v2.3.2.bin`,
  the C6 section below): BLE comes up (the keyboard central runs from the
  first frame), the slave answers ESP-Hosted 2.12.12's `Req_FeatureControl`,
  and WiFi joins a saved network when a holder brings the radio up (it is a
  lease, `.claude/rules/boards.md`). A sustained download needs ESP-Hosted's
  SDIO clock at 20 MHz on this board; `boards/MOYBYTE_GUITION_P4/sdkconfig.board`
  says why, and the host drives that clock, so a slave image needs no
  per-board build for it.

## The C6's firmware

**The C6 runs Guition's ESP-Hosted 2.3.2 slave, and its slave OTA cannot
take an image**, so it is reflashed only over its own UART (CN5, below). It
runs WiFi and BLE; it has no ESP-NOW shim, so ESP-NOW fails inert.

The OTA path is ESP-Hosted's slave OTA: `tools/board.py guition_p4 c6 URL`
streams the APP image at URL (served where the board's WiFi reaches it)
through the kernel updater's C6 sink (`native/moy_net/moy_ota.c`), checks its
size and sha256, hands it to the radio and reboots the console onto it. The
C6's partition table is Guition's: two 1536 KB OTA slots (`ota_0` at 0x10000,
`ota_1` at 0x190000), which the Waveshare's `c6_slave/` image (1.2 MB) fits.

What the unit has run, in order (2026-11-07):

- **As shipped**: an older Guition slave that answered neither
  `Req_FeatureControl` (two 5 s `rpc_core: Timeout waiting for Resp for
  [0x183]` per boot) nor the firmware-version RPC. Its OTA took the
  Waveshare's shimmed slave once, and that image ran everything on glass:
  WiFi, an https download, BLE and ESP-NOW, with Brick Siege matches against
  the Waveshare P4 in Python and Lua (the numbers are #66's).
- **Then**: `JC-C6-slave_v2.3.2.bin`'s app, flashed through the shimmed
  slave's own OTA as the proof of a way back. It runs WiFi and BLE and boots
  without the 0x183 timeouts, has no ESP-NOW shim, and **its OTA refuses every
  image**: `ota_end` fails `ESP_ERR_OTA_VALIDATE_FAILED` (`resp code [5379]`)
  for the shimmed slave and for its own image alike, with 1500- or 1024-byte
  writes, paced or not, and again for the shimmed slave from a dev image
  carrying `ffa9a89c8` (the image is exactly its own length, no padding, its
  appended sha256 checks). So the shimmed slave cannot reach this C6 over SDIO
  while 2.3.2 runs on it.

**Why (ESP-Hosted's own diagnosis,
<https://github.com/espressif/esp-hosted-mcu/issues/143> and #113 there):**
the slave's OTA handlers are a bare `esp_ota_begin`/`esp_ota_write`/
`esp_ota_end`, and `esp_ota_end`'s image check fails on what landed in flash,
not on anything the host sends. ESP-Hosted slaves 2.1–2.8 build in **QIO**
flash mode (`CONFIG_ESPTOOLPY_FLASHMODE_QIO` in their
`slave/sdkconfig.defaults.esp32c6`, removed in 2.9); older and newer ones
are DIO. An OTA replaces the app, never the bootloader, so this C6 keeps the
bootloader it shipped with under 2.3.2's QIO app. Of Espressif's
bootloader-by-app matrix only one pairing refuses every image: a DIO
bootloader under a 2.1–2.8 app, which corrupts its own OTA writes and which
they list as permanently OTA-broken, with no software way out. That is this
C6: its as-shipped slave answered no firmware-version RPC, and the vendor's
older merged image (`JC8012P4A1_C6.bin`, Dec 2024) carries a DIO bootloader. The vendor's merged
`JC-C6-slave_v2.3.2.bin` carries a QIO bootloader ("Enabling QIO for flash
chip" in its strings), which is why 2.3.2 takes OTAs when it is flashed
whole over the UART and not here. The Waveshare's `c6_slave/` image is
ESP-Hosted 2.12 (DIO), so once it is on this C6 with its own bootloader,
OTAs work again.

**Reception is set the same in both slaves**, by ESP-Hosted's sources at 2.3.2
and at our 2.12.12 (how Guition configured its own build is not published).
Neither picks an antenna (the module is the MINI-1U, whose antenna is on a
connector) nor sets a transmit power, and the country block is an example's,
off by default. Two things differ: a 2.3.2 slave joins by a sweep of every
channel and takes the strongest access point, whatever the host asks, where
2.12.12 does what the host asks (`moy_wifi_near_t`, `native/moy_net/moy_net.h`:
a sweep, or straight to the last one); and ours keeps the BLE controller awake
(`sdkconfig.moybyte`).

No C6 boot line reaches the P4: the P4 drives `C6_CHIP_PU` (GPIO54) and
reads `C6_IO2` (GPIO6), but `C6_IO9` (the boot strap, pulled up by R88) and
the C6's UART0 go only to **CN5**, so neither the C6's ROM UART loader nor
its SDIO download mode can be entered from the P4.

The way onto any C6 image that does not take an OTA is the C6's own UART:
header **CN5**, a 6-pin header beside the C6 module U7 (ESP32-C6-MINI-1U)
(`5-Schematic/5_ESP32-C6.png` in the vendor repo): 1 3V3, 2 GND, 3 U0TXD,
4 U0RXD, 5 IO9 (the boot strap, low at reset for the ROM loader), 6
CHIP_PU. A 3.3 V USB-UART adapter takes GND to pin 2, its RX to pin 3 and
its TX to pin 4, with 3V3 left off (the board's USB powers it). First park
the P4 in its own loader so it lets go of GPIO54 (`esptool --chip esp32p4 -p
<P4 port> --after no_reset chip_id`; R59 then holds CHIP_PU high), then pin 5
to GND and pin 6 briefly to GND start the C6's ROM loader. Back the C6 up first
(`esptool --chip esp32c6 -p <adapter> read_flash 0 0x400000 c6_backup.bin`),
then write the Waveshare's `c6_slave/` build whole, from its build
directory: `esptool --chip esp32c6 -p <adapter> -b 460800 write_flash
--flash_mode dio --flash_size 4MB 0x0 bootloader/bootloader.bin 0x8000
partition_table/partition-table.bin 0xd000 ota_data_initial.bin 0x10000
network_adapter.bin`. Free pin 5, reboot the console, and
`moy_c6.shim_version()` answers. A merged image written at 0x0 there
(`esptool --chip esp32c6 write_flash 0x0 <merged.bin>`) also rewrites
`otadata` blank, so the C6 boots `ota_0`. The vendor's two merged C6 images
(`JC-C6-slave_v2.3.2.bin` and `JC8012P4A1_C6.bin`, ESP-Hosted's
`network_adapter` built Aug 2025 and Dec 2024) are vendor binaries and stay
out of this repo: they are in the vendor repo above under
`8-Burn operation/Burn files/`.

## Open items (what a human with a finger and a desk decides)

1. ~~Touch calibration~~ — done on glass, 2026-09-06 (above).
2. ~~Orientation~~ — landscape 270 up, owner-verified on the desk.
3. **The C6 has no ESP-NOW shim** (the section above): the radio link
   (`runtime/run/players.py`'s `EspNowLink`) fails into an inactive link by
   design, and the publisher does not stage a `c6` block in this board's
   manifest.
4. Flashing the shimmed slave over CN5 (the C6 section's command) needs a
   3.3 V USB-UART adapter and a hand on the header: the C6's OTA cannot take
   it while 2.3.2 runs.
5. BLE keyboard (unverified: nothing paired), audio by ear (no speaker on
   our unit), backlight PWM dimming on glass.
