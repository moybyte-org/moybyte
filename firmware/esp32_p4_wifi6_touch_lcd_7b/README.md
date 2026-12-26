# Moybyte on ESP32-P4 (Waveshare ESP32-P4-WIFI6-Touch-LCD-7B)

The second device backend (#58): a 7" 1024×600 MIPI-DSI "desktop workstation"
tier next to the T-Deck pocket handheld. Mainline MicroPython v1.28.0
(`ESP32_GENERIC_P4`, C6 WiFi variant baked into our out-of-tree board def) +
our native modules via `USER_C_MODULES` — the build strategy both boards share
now (this board had it first; the T-Deck's port copied it).

The board is sold with either kind of ESP32-P4, and each needs its own image:
`./build.sh` for a chip of revision v1.x, `MOYBYTE_VARIANT=v3 ./build.sh` for
v3.1 or later (`native/p4/v3.md`).

REPL, WiFi via the C6, GT911 touch, SD, the DSI panel and the console run on
glass, the launcher under `WindowedWM`. Colours are canonical RGB565 (the
T-Deck's byte-swapped wire order is `PAL565_WIRE`), the DPI scans out a
`num_fbs` ping-pong, and the 180° panel mount takes both touch flips
(`flip_x` and `flip_y` in board.toml's `[profile.touch]`). Play speed comes from the
quiet-frame partial repaint (`WindowedWM.draw_stack`), the hardware-PPA game
composite and the async-composite overlap; the numbers are #58's and #66's.

**Settings' Screen turns it upright, 600×1024**, at the next start (board.toml's
`[panel] orientations`). The glass scans landscape, so there it takes the
Guition P4's `RotatedCompositor` (`native/moy_glass/moy_present_rot.c`) and its
paint buffers, and a full frame pays a rotation it does not pay landscape.

**BLE-HID keyboard support is hardware-paired (2026-07-13).** The central is
the kernel's (`native/moy_input/moy_hid.c` on NimBLE's host task,
`moy_ble_task.c`, since 2026-10-07): over the C6 on ESP-Hosted it discovers
HOGP service `0x1812`, bonds (Just Works, the bonds in NimBLE's NVS store),
prefers the Boot Host path (Protocol Mode `0x00`, then Boot Keyboard Input
for the keys), and writes make/break state and the typed byte into the kernel
table's `ble` source, which the frame takes before its edge snapshot. There is no
`bluetooth` module and nothing of it runs Python, so a soft reset leaves the
link up. `bt status` names the machine's state, its links up and its budget.
Settings' Bluetooth page lists every nearby HOGP peripheral; none is
connected until one is picked there, and then each paired one has a link,
reconnected after a reboot (moy_hid.h, SEVERAL PERIPHERALS): three at once
here, the C6 controller's links (`MOY_INPUT_BLE_LINKS`), and three paired,
NimBLE's bonds. Report-only keyboards
are decoded as the standard eight-byte report; a two-byte Consumer Control
report (one usage) is a media key, which the media service answers
(`native/moy_input/moy_hid.h`); arbitrary/NKRO Report Maps, bitmap consumer
reports, Classic-Bluetooth-only keyboards and gamepads are not supported.
A USB keyboard or mouse is the console's input too, below.

**The hardware PPA (Pixel-Processing Accelerator) is wired for the game
composite** (`moy_ppa`, ESP-IDF `esp_driver_ppa` SRM client, patched into
IDF_COMPONENTS like `esp_lcd`; `P4SystemCanvas.blit_game` and the kernel's front
take it through the one game composite, `native/moy_glass/moy_present_game.c`,
CPU fallback, and `present_frame` scales a compiled cart's direct-colour frame
from the cart's memory).
Colors verified pixel-identical via framebuffer readback. Two findings on
record:
- **The PPA only wins on UPSCALE composites.** The game→window scale is 2.6×
  (12.95→4.98ms; tiny source read + hardware scale). A full-screen 1:1 copy (the
  drag backdrop restore) is ~identical CPU vs PPA (~26ms, PSRAM-bandwidth-bound
  vs the DSI scan-out), and **sprite draws lose ~10× to `spr_batch`** even queued
  non-blocking (64× 16×16 = 4.57ms PPA vs 0.70ms CPU; per-op submit dwarfs a tiny
  blit). So both copies and sprites stay on the CPU — the PPA is scale-only.
- **Async-composite overlap** (a queued scale + `moy_ppa.sync` fence + a done-ISR
  counter): a quiet game frame defers the scan-out switch to the next loop
  (`P4Compositor.present_pending`), overlapping the PPA DMA with the input poll.
  +2–5fps; full paints stay blocking (`blit_game(defer=not full)`) so chrome
  never races the DMA.

`moy_runtime.run_ppa_smoke()` A/Bs the composite on glass.

**RENDER overlap is settled, not pending** — this list carried it as the next
lever long after it had been decided on glass (2026-07-27). Half of it shipped:
the **triple framebuffer**, `efcf5d1`. The other half, the **double game
canvas**, was reverted the day it was built — `26e1f9f`, whose verdict survives
as a NOTE at the defer site in `device/p4_canvas.py`, which is the copy to read
before re-proposing it. And #159's L2 bump (`1665425`) then reached the target
the whole lever existed for. Why, with numbers:
`docs/perf_native_gap_v1.md` §6; per-cart fps: `docs/perf/ledger.md`, never here.

OTA is wired on this board like every other: an update goes in through the
installer in `factory`, from the card the OS staged it on or, with no card,
over the C6 (`native/moy_installer/README.md`), and the installer's lines go
out on the CH343's UART. The high-speed USB OTG port,
the board's USB Type-A connector (Waveshare's wiki; its two Type-C are the
CH343 and the USB-Serial/JTAG), is the `usb` device API's host (`native/moy_usb/moy_usb.h`: HID reports,
CDC-ACM serial and USB-MIDI for the process holding it), so MicroPython's
TinyUSB device is off (`MICROPY_HW_ENABLE_USBDEV` 0 in `mpconfigboard.h`).
From boot it is also the console's own input: every USB keyboard and mouse
on it, a composite receiver's included, types and points as a
BLE one does (`moy_usb.h`, THE CONSOLE'S OWN INPUT; the bus at full speed
at most, `moybyte_patch_p4_usb_fsls_only`), and a pad in its HID mode is a
controller (`docs/controllers.md`). The same
port is Settings' USB drive (native/moy_usbdisk: the card as a drive on a
computer, the store held closed meanwhile), which refuses while a process
holds the `usb` API and otherwise stops the host until it is done; the
CH343 dev channel stays. Open
performance work lives in #58 and #77.

### The USB ports' 5 V, and the USB-C as a second host

From the board schematic (linked under Power / battery below), page 1, read
2026-12-05:

- **Both USB-C take power and never give it.** H1 (the CH343's, `USB0_5V`)
  and H2 ("USB1.1 Type-C", `USB1_5V`) each carry 5.1 kΩ on CC1 and CC2, so a
  Type-C cable sees a sink. Each VBUS reaches the board through an ideal
  diode, an AO3401 P-FET held by an MMDT3906DW pair (Q2/U4 and Q5/U23), onto
  `VCC'_5V`. Nothing drives either VBUS out: with the board powered from one
  USB-C, or from its battery, the other carries no 5 V. H2's data pair
  (`USB1P1_N/P`) is GPIO24/25, the P4's USB 1.1 PHY 0, where the
  USB-Serial/JTAG sits.
- **The USB-A is the one port that supplies 5 V, on USB and on battery.**
  `VCC'_5V` and the battery boost's `Boost_5V` meet at `VCC_5V` through two
  more of those ideal diodes (Q6/U24, Q3/U18); the power switch SW2 and its
  P-FET Q8 (DMP2066LSN) make `Core_5V`, and a DIO7003 current-limited switch
  (U2, EN pulled high by R2, no GPIO) gives the USB-A's `VBUS_OUT`.
- **The battery path** is under Power / battery: the boost runs only while
  no USB-C has 5 V.

H2 could carry a full-speed host electrically. The P4's full-speed OTG
controller reaches PHY 0 by `LP_SYS.usb_ctrl.sw_usb_phy_sel`
(`usb_wrap_ll_phy_select(0)` in IDF's `hal/usb_wrap_ll.h`), which moves the
USB-Serial/JTAG to PHY 1 (GPIO26/27) and so takes H2's console away; the
bench's console is the CH343. Two things stand between that and a second
port beside the USB-A (2026-12-05):

- **H2 gives a device no 5 V.** A pad there needs it from elsewhere: a USB-C
  OTG adapter with a charging input (the charger feeds the pad, and the board
  through H2's diode) or a powered hub that puts 5 V on its upstream port. A
  hub that waits for its host's 5 V before it attaches never does.
- **ESP-IDF v5.5's bundled USB Host Library runs one root port.**
  `usb_host_install` sets up one PHY, and `hub_install` initialises the one
  port `port_map` names ("Right now we support only one root port",
  `components/usb/hub.c`), so `peripheral_map = BIT0 | BIT1` runs only the
  full-speed one. Espressif's `espressif/usb` component (esp-usb,
  `host/usb`) added "USB Dual Host support on ESP32-P4" in 1.3.0 (2026-03-04)
  and overrides the bundled library on IDF 5.5.3 and later (its README); both
  ports at once go through that component.

### Serial dev commands (the REPL-alive board's affordance)

`run_desktop`'s loop reads whole lines from `sys.stdin` (the CH343 never
starves under the desktop, unlike the T-Deck), so a host script can drive the
UI while watching the glass:

- `tap <x> <y>` / `tap sysmenu` — synthetic tap at system coords / a named bar button
- `open settings|projects` — pop an app window deterministically
- `run <name>` — select the first cart whose title matches and RUN it
- `drag [frames] [step]` — grab the top window's title strip and oscillate it (step = px/frame amplitude scale, default 6; 30 ≈ a violent finger drag)
- `cache 0|1` — A/B the drag backdrop cache
- `union 0|1` — A/B the dirty-union gesture restore (window-sized backdrop re-stamp vs full-screen)
- `steady 0|1` — A/B the tick model's STEADY / FREE knob (#217; non-persisting)
- `bt status|scan|forget` — inspect/restart BLE-keyboard discovery or clear its local bond keys (`fast=(rx, drops, queued, peak, enabled)`)
- `bt trace 0|1` — print raw HID notification bytes, native queue age, and decoded held input state
- `recv <n> <window> [rate=<baud>] <path>` — take `n` RAW bytes off stdin into `<path>.new`, the payload at `<baud>` (see below)
- `quit` — leave the desktop for the REPL

**`recv` is the one command that stops reading lines**, and this board is the
one it was sized for: everything about its shape is this UART. Stdin here is a
4 KB ring in TCM (`tools/patch_stdin_ring.py`) fed by an ISR with **no flow
control**, so the host may only have one `window` of bytes in flight and must
then wait for the board's ack. The board acks a window as soon as it is in the
buffer and writes it after, so the next window crosses while the flash
writes; `[serial] window` in `board.toml` is **3072** here, three quarters of
the ring, so it lands whole however long that write or a heap collection
stalls the reader. The USB boards' window is 16384, because their
USB-Serial/JTAG backpressures for real.

The console UART runs at **115200** for every line -- `moy push`, a terminal
and the boot log all expect it -- and a file bigger than one window crosses at
`[serial] recv_baud` instead (**2 Mbaud**): `recv ... rate=<baud>` switches the
UART once `RECV ready` has left, a sync from the host proves the new rate
before any payload, and the board is back at 115200 the moment the last ack is
out, where a second sync meets it. A board that does not answer at the rate
costs the push one file's wait and the rest goes at 115200. The ISR drains the
FIFO a quarter full, resets it on an overflow and wakes the reader, which
`moy_serial.readinto` (`native/moy_serial`) runs from C, so the line is not the
limit at that rate: the flash store's write is.

A byte lost anyway is invisible to both ends, so the board never completes
that window: after `RECV_IDLE_MS` of silence it throws the window away and asks
for it again (`RECV retry`), and after `RECV_RETRIES` it removes the `.new` and
prints how far it got. A byte that arrives *wrong* is caught by the sha256 the
board takes by reading the file back. The T-Deck's README carries the rest,
which is shared. `recv` is the ONLY cart-push transport, so an image without
the command answers `REMOTE ? recv` and the tool stops with one line saying to
flash the board.

`moy_runtime.run_touch_calibrate()` (REPL-invokable) draws corner targets and
dumps raw/mapped GT911 samples for re-calibrating the touch knobs; the
body is `device/p4_desktop.run_touch_calibrate`, shared with the Guition P4.
The knobs are live attributes on the kernel's driver (`py touch.flip_x = 0`)
and baked into `mpconfigboard.h`'s `MOY_INPUT_TOUCH_*`.

## Build / flash

```bash
make firmware-build-p4                             # -> dist/p4/moybyte_p4.bin
make firmware-flash-p4 PORT=/dev/ttyACM0           # esptool @0x2000 (the P4 app offset)
make firmware-monitor-p4 PORT=/dev/ttyACM0         # miniterm @115200
```

(Raw equivalent: `ESPTOOL_STUB_VERSION=2 .venv/bin/python -m esptool --chip
esp32p4 --port /dev/ttyACM0 --baud 3000000 write_flash 0x2000
dist/p4/moybyte_p4.bin`; board.toml's `[flash]` has why that rate and stub.)

- `build.sh` runs in the board image (`tools/ci_image/board.sh`, whose
  ESP-IDF is the release `tools/upstream_pins.env` names, patched), clones
  MicroPython v1.28.0 into `.build/`, patches `esp_lcd` into the port's
  `IDF_COMPONENTS` (see below), and builds with `BOARD_DIR=boards/MOYBYTE_P4`.
  Built natively (`MOYBYTE_BUILD_NATIVE=1`) it clones ESP-IDF into
  `.build/esp-idf`, the checkout every other board's native build reuses.
- Serial is the CH343 USB-UART bridge (`/dev/ttyACM0`); `mpremote` works, and
  unlike the T-Deck there is no native-takeover USB starvation — the REPL stays
  available.

## What's here

- `boards/MOYBYTE_P4/` — out-of-tree board def: the `C6_WIFI` variant's
  sdkconfig fragments + `sdkconfig.board` (PSRAM @ 200MHz, 32MB flash, the
  custom partition table) + `partitions-moybyte-p4.csv`: the table at
  0x10000 and otadata at 0x1D000, one 8.5 MiB app slot (`ota_0`) beside the
  installer in `factory` (#385, `native/moy_installer`), the 128 KiB coredump
  partition a panic writes its ESP-IDF core dump to (`tools/coredump.py`
  reads it), `pmem` (128 KiB, `native/moy_store/moy_plog.h`), with the tail
  from 0xA20000 to 32 MB left unlisted (its code area at the end, mapped
  past the 16 MB line by the bootloader's 32-bit cache reads,
  `native/moy_store/code_area.md`, section 1) so mainline auto-builds the vfs over it; a cable
  flash that moves it erases the new store's first blocks and the store
  re-seeds, see the CSV. The build prints the app slot's headroom and the
  installer's.
- `native/p4/moy_dsi/` (repo root — the P4 SILICON tier since 2026-09-06, shared
  with the Guition JC8012P4A1C and staged here by `board.toml` `[native.p4]`;
  this board names `MOY_DSI_PANEL_EK79007` in its `mpconfigboard.cmake`) — the
  panel module: vendored `esp_lcd_ek79007` v2.0.2
  (Apache-2.0, ESP component registry) + `modmoy_dsi.c` exposing
  `init() / fb() / flush() / set_pattern() / deinit()` and `WIDTH/HEIGHT`.
  DPI mode: the DSI peripheral **continuously scans a PSRAM framebuffer** —
  there is no per-frame flush transfer (the T-Deck's ~28ms tx_color ceiling
  does not exist on this board); `flush()` is only a CPU-cache msync so the
  scan-out DMA sees writes. Native `framebuf` over `fb()` does a full-screen
  redraw in ~29ms; MicroPython memoryview slice writes are the usual
  interpreted tax (~10s/screen) — real rendering goes through native code.
- `native/micropython.cmake` — the `USER_C_MODULES` entry point: `moy_dsi` +
  the shared `moy_gfx`/`moy_alloc` staged from the T-Deck tree into
  `native/.staged/` by build.sh (single source of truth stays in
  `native/`; both are plain-C usermods
  whose S3-only pieces are include-guarded, so they compile unchanged on the
  P4's RISC-V). `moy_gfx` grew `blit565_scale` for this port — the ONE-call
  integer-upscale composite the windowed presentation needs. `moy_web` is
  staged the same way: it names the **browser console this image serves**
  (the digest of `firmware/web_runner/dist`'s pack, `tools/gen_web_blob.py`),
  and the loader boots, and the webhost serves, only the pack with that digest, so
  a flashed board never serves a console older or newer than its own firmware
  (`.claude/rules/web.md` carries the rule and what follows from it).
- `modules/` — the P4-authored device backend (tracked) + build-staged copies
  (gitignored; see `.gitignore`'s whitelist):
  - `moybyte_shell.py` — boot entry (`main()`): this board's name, its `MODE`
    string and the `panel` smoke below it, over the shared ladder in
    `device/boot_shell.py`. `s.MODE = "panel"` flips to the DSI hardware test
    pattern. Ctrl-C in the desktop loop drops to the REPL (no native-takeover
    USB starvation on this board).
  - `moy_runtime.py` builds the compositor: the kernel's
    `moy_glass.DsiCompositor` over `moy_dsi` and `moy_ppa`
    (`native/moy_glass/moy_present.h`: the triple-buffer rotation, the
    deferred present and its fences), held dark until the first composed
    frame; the backlight (GPIO32 active-low, the `MOY_DSI_BL_*` defines, an
    LEDC PWM channel at the kernel's level: `native/moy_glass/moy_light_ledc.h`)
    is `moy_glass.backlight`, the panel entry the recovery floor lights it with.
  - the GT911 is the kernel's driver (`native/moy_input`, I2C0 SDA7/SCL8 @
    0x5D on the kernel's bus, native 1024×600 coords), named in
    `mpconfigboard.h` (`MOY_INPUT_TOUCH_*`, both flips for the 180° panel
    mount), and polled once a frame by the input stage's `moy_input.kick()`.
  - the BLE HID keyboard is the kernel's central (`moy_input.ble()`, above),
    here over the hosted C6. Settings can enable/disable, scan/pick, and
    connect or forget each paired peripheral; the paired list and the enable
    gate persist in NVS beside NimBLE's bonds, which a cable flash keeps
    (`tools/board_flash.py`, `--wipe-nvs` to reset it). Radio or protocol failures degrade to touch-only.
  - `moy_runtime.py` — the P4 backend: `P4SystemCanvas` (`device/p4_canvas.py`
    since 2026-09-06, shared with the Guition P4; a `DeviceCanvas` over
    the DSI framebuffer + the system-surface contract: `font_scale` text via
    the native text kernel, font-scale window layers, and the `blit_game` /
    `blit_cover` native composite hooks `wm_windowed`/`wallpaper` probe for)
    and `run_desktop()` — this glass's arguments (name, compositor, touch,
    constants) to `device/p4_desktop.py`, the P4 tier's body shared with the
    Guition P4, which constructs the 1024×600 system canvas + the fixed
    320×240 off-screen game canvas and hands **`WindowedWM`** (#73's tier, on
    its intended hardware) to the shared boot spine `device/desktop_spine.py`.
    Carts live on the TF card when one mounts (the SD bullet below) and
    otherwise on the internal-flash VFS at **`/moy/carts`** (`desktop_spine.CARTS_ROOT`) — NOT
    `/moybyte/...`, which shadowed the then-frozen `moybyte` package and killed a
    boot; see the constraint below. A card is optional here.
  - Staged at build (canonical sources elsewhere), and **declared in
    `board.toml`** since #161 Phase 3 rather than listed in `build.sh`: the
    whole shared console from `runtime/` as a **denylist** — everything crosses
    except the files that board file names, each with its reason, which is how
    `wm_windowed.py` and its halves come across here and are denied
    on the S3 — plus the device tier from `device/` (`[modules.device]`:
    `device_canvas`, `device_api`, `p4_canvas`, `p4_desktop`, `desktop_spine`,
    `moy_ota`, `moy_webhost` and the rest, an **allowlist**, and it stays one:
    not every board drives every piece of that tree), and the generated
    `carts_data.py`. The stager prunes untracked strays it did not stage — the
    frozen manifest freezes this whole directory, so an unstaged module used to
    stay in the image indefinitely.

## Hard board constraints (hardware-confirmed; don't re-learn these)

- **PSRAM must run at 200MHz** (`CONFIG_SPIRAM_SPEED_200M` +
  `CONFIG_IDF_EXPERIMENTAL_FEATURES`, set in `sdkconfig.board`). At the
  default speed the 1024×600@60Hz scan-out (~104MB/s) underruns
  ("can't fetch data from external memory fast enough").
- **L2 cache is 256KB** (#159). The IDF-default 128KB thrashes under the
  desktop working set (Brick Siege busy 15.5→8.0ms on the flip alone); at
  512KB the console keeps too little internal SRAM to build on
  (`docs/perf/levers.md`, "A 512 KB L2 cache on a P4"). The image is linked
  for 512KB (`CONFIG_CACHE_L2_CACHE_512KB`, set in `sdkconfig.board`) and each
  start sets the 256KB (`native/moy_kernel/moy_l2.c`), so the static data has
  183KB of SRAM and none past it. A new `sdkconfig.board` option used to
  need adding by hand to `build.sh`'s guard list or a warm build shipped a
  stale image (this bit once, and again on the S3 boards' WiFi work); since
  2026-08-21 `moybyte_sdkconfig_guard` derives what it checks from
  `sdkconfig.board` itself, so writing the option down here is the whole
  step — and it also reports a setting ESP-IDF's Kconfig REFUSED, which is
  how the S3 boards' out-of-range BLE knob was found.
- **The SD slot is powered from the P4's internal LDO channel 4** — stock
  MicroPython never enables it, so without it the card times out
  card-or-no-card. `native/moy_sd/moy_sd.c` pokes it before the card's first
  command: `0x501151D8 |= (1<<7)|(1<<14)` then `|= (1<<8)`
  (PMU_EXT_LDO_P1_0P2A: SW-own, tie to 3.3V rail, power on; the register is
  board.toml's `[profile.card]` `ldo_reg`), then brings slot 0 up once from
  the board.toml `sdmmc0` row (4-bit, 20 MHz; never torn down). The console
  calls it as `moy_sd.up()` from `device/p4_desktop.py`'s `p4_card` (shared
  with the Guition P4), and the kernel's recovery floor with no VM; then
  `moy_store.card` mounts the store's own volume
  over it — the kernel's FATFS with the card's read cache
  (`native/moy_store/moy_card.c`), each transfer's bounce in PSRAM, which this
  host's DMA reaches.
- **A card that mounts IS the cart store** (`device/card_store.py`; the T-Deck's
  and the Guition S3's model, minus their bus-sharing machinery — this slot
  shares nothing). Mounted once at `/sd`; the carts and the system documents
  beside them (`system/settings`, `wifi.json`, `shared.moygfx`) live under
  **`/sd/moybyte/`** — the T-Deck's layout, so nothing lands at the card's root.
  FAT32 and **exFAT** both mount: the esp32 port leaves FatFS's exFAT off
  (`MICROPY_FATFS_EXFAT`, set in `mpconfigboard.h`), and a card over 32GB ships
  exFAT. No card, a card that will not construct, a filesystem the build cannot
  read, or a card whose store cannot be made all boot on the internal store with
  one `SD: ...` line; `card_store.STATUS` carries the verdict for the dev channel
  (`py __import__("card_store").STATUS`), since a boot line printed before a
  serial host attaches can be dropped. With a card in the slot the desk says it
  too, once a boot, in a dialog with OK (`Notices.card_trouble`): a card that
  mounted and whose store then failed ("Can't use this card": its carts stay on
  it, copy them on a computer, then reformat it or try another card), and a
  filesystem the build cannot read ("This card can't be read": reformat it as
  FAT32 or exFAT), each with the cause exact as its last line. An empty slot
  says nothing. ONE store per boot, chosen before anything
  is written: a card put in later is picked up at the next boot, and the internal
  store stays as it was. The OTA directory (`/moy/update`) and the BLE bond store
  stay on the internal VFS — they are the device's, not the card's.
- **SDMMC slot 1 belongs to the C6** (ESP-Hosted WiFi transport, pins
  CLK18/CMD19/D0-3=14-17/reset 54). Constructing `machine.SDCard(slot=1)`
  panics the board. SD card = slot 0, C6 = slot 1, panel = DSI — three
  separate buses, so the T-Deck's #56 SD↔display war does not exist here.
  The two slots share one host and its DMA, which a restart brings to idle
  before resetting it (`moybyte_patch_p4_restart_system` in
  `tools/esp32_build_lib.sh` says why): reset mid-transfer, it left the
  AXI interconnect deadlocked and both slots failing until a chip reset,
  which `native/moy_sd`'s boot check now makes (THE AXI DEADLOCK).
- **WiFi needs NO C6 flash**: the factory ESP-Hosted slave firmware on the C6
  is compatible with v1.28's hosted host and the wiring matches the Espressif
  Function EV board the stock config targets.
- **Bluetooth is C6-hosted BLE, not Classic Bluetooth.** The board definition
  already enables MicroPython Bluetooth central/GATT client + pairing/bonding
  (`CONFIG_ESP_HOSTED_NIMBLE_HCI_VHCI`); HCI shares the C6's SDIO transport with
  WiFi. Only BLE/HOGP keyboards can work — a Bluetooth 3.0/BR-EDR-only keyboard
  will never appear in the scan. With no keyboard picked nothing scans in the
  background; the picked one's discovery retries with a 5-second idle gap so
  an absent keyboard does not keep the shared radio in a continuous scan. The
  ESP-IDF 5.5 DPI driver restarts its full-frame DSI DW-GDMA transfer from a
  default low-priority completion interrupt; ESP-Hosted SDIO bursts during BLE
  connection could delay that restart past vertical blank and briefly turn the
  panel blue even though both framebuffers were valid (#106). The build's
  `patches/p4_esp_lcd_dsi_underrun_hook.patch` raises ESP-IDF's dedicated DSI
  bridge interrupt and the scan-out DMA restart interrupt to priority 3 and
  counts each underrun through `moy_dsi_note_underrun`.
  `CONFIG_LCD_DSI_ISR_CACHE_SAFE` keeps that path in IRAM. Repeated
  hardware connects produced no blue frames and left the bridge-underrun counter
  at zero. Keep
  `CONFIG_BT_NIMBLE_TRANSPORT_ACL_FROM_LL_COUNT=64` in `sdkconfig.board`: the
  upstream 24-packet host pool was hardware-confirmed to exhaust during keyboard
  autorepeat (`vhci_drv: Rx: alloc_acl_from_ll failed`), dropping HID input
  reports; the larger pool is burst protection.
- **USER_C_MODULES cannot add IDF components** — the usermod cmake is skipped
  during idf.py's early-expansion phase, which is when component `REQUIRES`
  are collected. `build.sh` patches `esp32_common.cmake`'s `IDF_COMPONENTS`
  list instead (idempotent sed).
- **A root-level VFS dir named like a frozen module shadowed it** while `''`
  preceded `.frozen` on `sys.path`: the first console boot seeded
  `/moybyte/carts` and the next boot died with `ImportError: no module named
  'moybyte.input'`. The flash store root is therefore **`/moy/carts`**. Every
  console board's `boot.py` puts `.frozen` first (2026-10-05, #224), so a
  frozen module now wins over a flash file or dir of its name; still never
  name a VFS root dir after an importable module.
- **The PPA driver INVALIDATES the whole out-picture buffer at submit** — any
  CPU frame writes not yet flushed from cache are silently DISCARDED (pixels
  revert to stale PSRAM content; glass-confirmed as speed-scaled desktop
  droppings during drags). `moy_ppa.srm_blit` therefore does a C2M writeback of
  the dst buffer before every submit, and an async op must still be the frame's
  LAST framebuffer write (the WM registers the drag stamp; `P4Compositor.flush`
  kicks it after the bar/chips/cursor have drawn).

## Power / battery (measured draw + board schematic + vendor datasheets)

Derived from the [board schematic](https://files.waveshare.com/wiki/ESP32-P4-WIFI6-Touch-LCD-7B/ESP32-P4-WIFI6-Touch-LCD-7B.pdf),
the [ETA6098](https://www.eta-semi.com/wp-content/uploads/2022/03/ETA6098_V1.1.pdf)
and ESP32-P4 datasheets, and TRM ch.14 — the wiki's spec page omits every number
below, so re-check against those, not against it.

- **Measured draw: 2.85W (0.58A @ 4.91V), full brightness** (2026-07-27, KEWEISI
  inline USB meter on a power bank). Note the 4.91V — you do not get a clean 5.00V
  at the port, and the board sees less again after cable drop. **Trust only the
  meter's live V/A: its mAh and elapsed-time counters accumulate across sessions
  until RESET**, so any average or efficiency derived from them is garbage unless
  you zeroed it first (an earlier read of this section did exactly that and had to
  be retracted).
- **Desk idle draws the SAME 2.85W as a running game** — hardware-measured, and the
  single most important power fact about this port. The frame loop runs flat out
  regardless: the redraw gate skips *drawing*, not the loop, and DPI mode scans
  PSRAM continuously whether or not a pixel changed. **There is no idle power state
  at all**, so battery life is a constant, with no mixed-use discount to bank on.
  Datasheet light-sleep is 0.8mA and deep-sleep 12µA (Table 5-8), so the headroom
  is enormous and entirely unclaimed.
- **The SoC-vs-backlight split is UNMEASURED — do not quote one.** Datasheet
  Table 5-7 puts the SoC at 150mA @3.3V typ (400MHz, dual-core 32-bit data access,
  all peripheral clocks enabled) ≈ 110-150mA @5V through the buck, i.e. ~0.55-0.75W
  of the 2.85W, but that is inference and the idle==game result neither confirms
  nor refutes it. **One reading with the backlight blanked settles it** (`BL_CTRL`
  = GPIO32, active-low, so drive it high): a drop to ~0.8W means the panel is ~70%
  of the budget and dimming plus idle-blank are the whole game, with the CPU-side
  levers (DCDC, frequency scaling) rounding errors; a drop to only ~2W means the
  SoC is far above its datasheet figure, which would point straight at the DCDC
  below never being switched on. Those outcomes lead to opposite work — measure
  before building either.
- **Charger: ETA6098** (U20), a *switching* buck charger + L10 2.2µH/3A. Charge
  current is set by R89 at ISET: **82K → 2A** (what's fitted), 150K → 1.2A, 2.5A
  part max; 4.2V EOC, 130mA termination, 200mA pre-charge. **No NTC/thermistor
  pin** — there is no battery temperature sensing anywhere in this circuit, so any
  pack must bring its own protection board with thermal cutoff. It charges from
  `VCC'_5V`, the two USB-C ports' 5 V behind their ideal diodes.
- **Boost: SCT12A0DHKR** (U21, L9 2.2µH 8A) makes `Boost_5V` from BAT (FB
  360K/110K). A BSS138 (Q4) whose gate is `VCC'_5V` holds its EN low while
  either USB-C has 5 V, so it runs only on battery; `Boost_5V` joins
  `VCC_5V` through an ideal diode, and from there the USB-A's 5 V (above). BAT
  also reaches GPIO20 through R92 200K / R93 100K, the battery's gauge
  (board.toml's `battery` row, `device/battery.py`: the pin reads a third of
  BAT). The ETA6098's STAT drives the LED beside it and no GPIO, and no pin
  sees `VCC'_5V`, so BAT's voltage is all the console reads of the power
  path: at the charger's 4.2 V hold (`hold_mv`) a USB-C feeds the board and
  no cell's level reads. An empty socket on USB reads the charger probing for
  a cell instead, a sawtooth from about 0.6 V up to as much as 3.5 V every
  two seconds or so (2026-12-13), whose top alone would read as a low cell:
  the gauge answers the lowest of its last reads, which the sawtooth puts
  under any cell's. The socket is mostly empty (owner, 2026-12-05), so the bar
  then shows no battery at all; a cell alone, under the board's load, reads
  below the hold and gives its level.
- **Battery connector J4 is 2-pin (GND/BAT)**; the wiki calls it MX1.25, rated
  ~1A per contact — **a mismatch with the fitted 2A charge setting**. Either bypass
  J4 (solder leads / JST-PH / XT30) or swap R89 to 150K for 1.2A. Meter the polarity
  before first connection: the wiki says "forward polarity" and many pigtails ship
  reversed.
- **Runtime rule of thumb: ~1.2h per 1000mAh** of 1S pack at the measured 2.85W
  (~856mA drawn from the cell after board regulation) — and since idle costs the
  same as play, that is a flat figure, not a best case. 3× 18650 ≈ 12h, charging in
  ~6h at 2A (0.19C); 2× ≈ 8h. Claiming an idle state would move this more than
  another cell would.
- **The external DCDC is populated but its use is UNVERIFIED.** U5 `MP1605GTF-Z` +
  L2 1µH/4.2A produce `ESP_VDD_HP` 1.2V, with the chip's `EN_DCDC`/`FB_DCDC` wired
  to its EN/FB. TRM §14.4.1.1: the chip powers up on the *linear* HP system
  regulator and "it is recommended to switch to the DCDC power supply for better
  efficiency and load capacity". Nothing in this port touches it (we only acquire
  LDO chan 3 for the DSI PHY and poke LDO4 for SD, both above). Worth ~0.2W of the
  2.85W if the switch is not already happening in IDF startup, and potentially far
  more if the backlight-blank reading above comes in high — measure before/after
  rather than assuming either way.
- **Backlight driver: AP3032KTR-G1** (U12) boost, LED+/LED−, EN = `BL_CTRL` =
  **GPIO32 active-low** (same pin as the board map below) — PWM-dimmable, and per
  the split above it is the single biggest power lever on the board.
- **VDD_BAT is the RTC backup domain, NOT a system battery input** (TRM §14.4.1.4:
  it powers the LP regulators and LP clocks only when VDD_ANA is off). It goes to
  the **CR1220 holder** (BAT1) — fit a *rechargeable* LIR1220 or leave it empty, as
  the board charges that cell.
- **VDDO_FLASH / VDDO_PSRAM / VDDO_3 / VDDO_4 are each rated 50mA max**
  (datasheet Table 2-12). The SD slot runs off LDO4 → VDDO_4, and SD write bursts
  routinely exceed 50mA — worth remembering before chasing SD write flakiness in
  software.

## Board map (from the factory xiaozhi boot log + Waveshare/xiaozhi sources)

- Panel: **EK79007**, 2-lane MIPI-DSI @ 900Mbps, 1024×600 RGB565, DPI clock
  60MHz, a 69.7Hz refresh (the vendor's 52MHz is no whole divisor of the
  240MHz PLL; `MOY_DSI_DPI_MHZ` in `native/p4/moy_dsi/modmoy_dsi.c` says why
  the image sets 60); LCD reset GPIO33; **panel mounted 180° rotated**; DSI PHY power =
  LDO chan 3 @ 2500mV; **backlight GPIO32, active-low**.
- Touch: **GT911** (same chip as the T-Deck) on I2C **SDA=7 / SCL=8** @ 0x5D,
  INT/RST not wired; self-configured for 1024×600; plain status-register
  polling works.
- Audio: ES8311 codec (0x18) + ES7210 quad-mic (0x40) on the same I2C bus;
  I2S MCLK13/WS10/BCLK12/DIN11/DOUT9; PA enable GPIO53.
- Boot button GPIO35. No camera fitted (empty MIPI-CSI socket); the image carries no camera driver, so `moybyte.camera` is None.
- **Web Serial (the website's flasher) fails with "The device has been lost"
  after any pyserial tool has touched the port.** Not a hardware fault and not a
  disconnect — the port stays enumerated, and udev reports no remove event.
  pyserial sets `VMIN=0, VTIME=0` on the tty, that survives the process that set
  it, and Chrome maps the zero-byte read it then gets to a disconnect. So
  `esptool`, `miniterm`, `mpremote` or `tools/p4_autotest.py` leaves the port
  unusable to the browser until it is replugged. Confirmed by opening an idle
  port from Chrome with no data flowing: `min = 0` errors instantly at 0 bytes,
  `min = 1` holds the port open. Fix either way:

  ```bash
  stty -F /dev/ttyACM0 min 1 time 0     # or just unplug and replug the board
  ```
- Factory firmware (xiaozhi AI assistant) backup: `dist/p4/factory_full_32MB_backup.bin`
  (local only, gitignored) — restore with `write_flash 0 <file>`.

## Free pins

`board.toml`'s `[hardware]` leases these, the pins the board map above gives
nothing (`docs/os_2026-11/hardware.md` §1): GPIO0, GPIO1, GPIO2, GPIO3,
GPIO4, GPIO5, GPIO6, GPIO21, GPIO22, GPIO23, GPIO28, GPIO29, GPIO30,
GPIO31, GPIO45, GPIO46, GPIO47, GPIO48, GPIO49, GPIO50, GPIO51 and GPIO52.
Every other pad has its own row there: the OS's buses, the strapping pins 34
and 36, and both USB 1.1 PHYs (24–27).

UART1 and SPI2 are leased on these pins too (`uart1`: TX GPIO47, RX GPIO48;
`spi2`: SCK GPIO49, MOSI GPIO50, MISO GPIO51), rows that ride the gpio row:
those are their defaults, and a lease may route either unit to other pins of
the row through the GPIO matrix.
