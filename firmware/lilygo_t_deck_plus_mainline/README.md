# T-Deck on mainline MicroPython (no LVGL, no fork)

This is the LilyGO T-Deck Plus built **the way the P4 is built**: mainline
MicroPython + an out-of-tree board definition + `USER_C_MODULES`. One build
strategy for the whole project.

**THIS IS THE ONLY T-DECK BUILD.** The lvgl_micropython fork build this port
was written against was **deleted 2026-08-17** (`a02bb33`): this port measured
2 ms/frame faster on the Bench referee and is the only build whose serial RX
works. Every "the fork ..." comparison below is therefore HISTORY — the
measured record of what the port was verified against, kept because those are
the numbers that justify this board's settings. The shared trees this build
stages from are repo-root: `native/`, `patches/`, `device/`, `runtime/`.

**The port came up stage by stage on glass (owner, 2026-08-16)**: panel, touch,
keyboard, SD, audio and the shared console, each one commit whose message says
what to look for, so a misbehaviour bisects by flashing the last good one. The
ST7789 runs on mainline with no LVGL anywhere, the question stage 1 existed to
answer. The first console image ran at about half the fork's frame rate, and
the whole difference was a blocking flush paying the full 153,600 B transfer
inside the frame; stage 7's flush overlap fixed it. Two `pump=` fields look
alike and are not one instrument: HITCH's `pump=%.1f`, and the `PUMP` line,
which `_diag_pump` emits only when `comp.bounce_flush` is set, so **the `PUMP`
line appearing at all is the proof the overlap is in an image.** The frame
rates are `docs/perf/ledger.md`'s; "the compositor" below says what to watch if it regresses.

Stage 2 also settles where the module list lives: `board.toml` + `tools/board_config.py`,
the same declaration every board uses, and the whole shared console
stages from here on. That is deliberate and it is explained in the file: the
stage commits are bisect points, so consecutive images should differ by the
subsystem under test and not also by a megabyte of frozen bytecode.

### What it replaced

This build replaced the LVGL fork (deleted 2026-08-17) with the same console
and the same browser bundle in a much smaller image: LVGL, `lcd_bus`,
`st7789`, `task_handler`, `rgb_bus`, `spi3wire` and the fork's `i2c` are simply
not in it, and the panel is one C file. Both builds stamped OTA board id
`tdeck` against a byte-identical partition table, so a payload from either
installed into the other's inactive slot — which made the migration an OTA
rather than a cable flash. The build prints the image's headroom; nothing else
is current. The table is one 8 MiB app slot beside the installer since
2026-12-09 (#385), with the 128 KiB coredump partition after it (2026-11-09:
a panic's ESP-IDF core dump, `tools/coredump.py`) and the pmem log's after
that (2026-11-18, `native/moy_store/moy_plog.h`); the table's CSV,
`boards/MOYBYTE_TDECK/partitions-moybyte-tdeck.csv`, carries why.

---

## Build and flash

```bash
# build (first run clones micropython v1.28.0 into .build/, ~4 min; warm ~40s)
./firmware/lilygo_t_deck_plus_mainline/build.sh

make firmware-flash-tdeck-mainline PORT=/dev/ttyACM0
make firmware-monitor-tdeck-mainline PORT=/dev/ttyACM0
```

**The flash needs no hands.** `board.toml`'s `[flash]` declares
`before = "usb_reset"` -- esptool's USB-Serial/JTAG reset sequence, which drives
this board into the ROM loader over its own USB. esptool's *default* reset does
not (it write-times-out against a wedged node); `usb_reset` connected in every
state tried, measured 2026-08-17.

**There is no BOOT button on a T-Deck**, which is why that matters. The
trackball CLICK is GPIO0, so holding it in while powering the board on is the
way into the loader when even `usb_reset` cannot connect -- a last resort, not
the procedure.

Outputs land in `dist/tdeck_mainline/`:

| file | what it is | where it goes |
|---|---|---|
| `moybyte_tdeck.bin` | bootloader + partition table + the installer in `factory` + the OS in `ota_0`, merged | cable flash at **0x0** (the S3's bootloader offset; the P4's is 0x2000) |
| `moybyte_tdeck_app.bin` | the OS alone | what an update installs into `ota_0`, through the installer |
| `moybyte_tdeck_installer.bin` | the installer alone (`native/moy_installer`) | `factory`, at 0x20000; what an update's installer block writes |
| `moybyte_tdeck_install.bin` | the merged image, then at the internal store's 0x9A0000 an empty store (`tools/store_image.py firmware/lilygo_t_deck_plus_mainline`) | the website's install at **0x0**: it erases the internal store, an SD card is not touched, and the browser console comes online |

The board has one app slot beside the installer (#385): the OS in `ota_0`, the
installer in `factory`, which takes an update from the card the OS staged it
on, or over Wi-Fi with no card (`native/moy_installer/README.md`). The merged
image leaves `otadata` (0x1D000) erased, and the flash target erases it too, so
the bootloader boots `factory` once: the installer finds the OS in `ota_0`
verifying and gives it the boot.

### Which mode an image boots

`modules/moybyte_shell.py` carries one `MODE` string. Every mode except
`"desktop"` is **self-terminating** — it paints, prints and returns to the REPL
rather than taking the loop over, so a bring-up program never spends a REPL the
owner might still have had. From a live REPL any of them can be re-run without
a reflash:

```python
import tdeck_smoke
tdeck_smoke.touch()                       # or panel() / keyboard() / sd() / audio()
```

#### `MODE = "panel"` (stage 1)

Expected on the glass: eight vertical colour bars — white, yellow, cyan, green,
magenta, red, blue, black, left to right — over the top three quarters, and a
16px white/black checker across the bottom quarter.

```
Moybyte T-Deck (mainline) boot
Moybyte T-Deck (mainline) shell starting -- mode=panel
Moybyte panel: init
Moybyte panel: 320x240 nfbs=2 madctl=0x68 gfx=True
Moybyte panel: backlight ON -- expect 8 colour bars over a checker
Moybyte panel: flushes=8 last=NNNNNus (NN.N fps ceiling)
Moybyte panel: pump (NNNN, N, N, NNNN, 5)
Moybyte panel smoke done -> REPL
```

`last=` is the WALL transfer span, kick to fully out, and the overlap does not
shrink it — the bus moves 153,600 B at whatever rate it moves them. What the
overlap changes is how much of that the CPU waits for, which is the console's
`flush=` and `bounce_stats()[…]`. The smoke fences with `comp.sync()` before
reading, because `flush()` now returns with the frame still going out.

| what you see | what it means |
|---|---|
| nothing on serial at all | not the panel — bootloader/partition/flash-mode |
| serial runs, screen stays dark | backlight (GPIO42) or the board power rail (GPIO10) |
| screen lights, shows noise | init sequence went out but `show()` did not land |
| bars appear, but rotated / mirrored | MADCTL. `moy_lcd.set_madctl(0x28)` / `0xA8` / `0xE8` at the REPL — no rebuild needed |
| bars appear with wrong colours | red/blue swapped = the BGR bit; washed out = a gamma command was rejected |
| rows sheared diagonally | stride — a `WIDTH`/`row_bytes` mistake |
| a seam every 48 rows | the flush banding — a continuation band sent a command |
| flicker or tearing | the ping-pong, or the #66 flush overlap refilling a bounce slot under a live DMA. `async_flush=False` on the `BandedCompositor` in `modules/moy_runtime.py` is the one-flag revert that tells the two apart; `BandedCompositor(moy_lcd, nfbs=1)` disables both |
| `flush timed out` | `on_color_trans_done` never fired — the completion fence, not the panel |

#### `MODE = "touch"` (stage 2)

Five yellow boxes — four corners and the centre — on a dark field, with
`TOUCH THE BOXES` across the top. Touch one: a crosshair follows the finger
(red on the press frame, green while held) and the bottom line reads
`map=<canvas coords> raw=<straight off the GT911>`. Runs 60s, then returns.

```
Moybyte touch: available=1 addr=0x5d int_pin=16 gate=on
Moybyte touch: map knobs swap=False flip_x=False flip_y=True raw=320x240
TAP 1 map=(26,26) raw=(26,213)
Moybyte touch: reads=NN max=N.Nms over5=N over20=N int_edges=NN skipped=NN
```

This is also the first pass through `DeviceCanvas` on this build, so a screen
that draws at all proves the RGB565 raster, the `moy_gfx` kernel and the
petme128 text kernel as a side effect.

| what you see | what it means |
|---|---|
| `available=0` / `GT911 not found on I2C0` | the controller did not answer at 0x5D or 0x14 on I2C0 (SCL 8 / SDA 18) — wiring or the I2C bus, not the mapping |
| taps land in the WRONG box | the mapping. `raw=` climbing while `map=` falls names the flipped axis: set the driver's `flip_x` / `flip_y` / `swap_xy` from the REPL (`moy_input.touch(320, 240).flip_x = 1`) and re-run `tdeck_smoke.touch()` — live attributes, no rebuild; bake the winners into `mpconfigboard.h`'s `MOY_INPUT_TOUCH_*` |
| crosshair lags or sticks | `over20` on the I2CSTAT line. The GT911 clock-stretches 20-45ms on most finger-down reads (#74), which is why the kernel passes it on the input task, off the loop |
| `gate=OFF (blind polling)` | the INT pin (GPIO16) could not be claimed. Touch still works; it just spends bus time on every pass |

#### `MODE = "keyboard"` (stage 3)

Two 15-second phases on the kernel's driver and its input task, one pass a
frame. A **moving green bar** runs across the top the whole time — a frozen
bar is a frozen loop, which is the failure this smoke exists to make visible
without a stopwatch. Under it: the last key byte, the held buttons lit green,
and everything typed so far.

| phase | what it proves |
|---|---|
| 1 ascii | the C3 answers at 0x55 and returns clean 1-byte ASCII — the mode the code editor runs in. **A held key does not repeat**; that is correct, not a fault |
| 2 raw | `0x03` took, and reads return five bytes. **Hold W and the `up` chip stays lit** — that is the whole reason raw mode exists. **Hold Mic and the `start` chip lights**; in phase 1 only Shift+Mic does (below) |

```
Moybyte kbd: available=1 raw_allowed=True task_stack_free=NNNN
Moybyte kbd: 1 ascii    frames=NNN loop_max=NNms over20=N | i2c reads=NNN max=NN.Nms ...
Moybyte kbd: 2 raw      frames=NNN loop_max=NNms over20=N | i2c reads=NNN max=NN.Nms ...
Moybyte kbd: reverted to ASCII -- raw_mode=False task_stack_free=NNNN
```

**Read it like this.** The C3 clock-stretches; measured stalls on this board
run 21–60ms. They land on the input task (#69), never in the loop, so
`loop_max` stays near the flush cost while `i2c max=` is as bad as the bus
makes it. A `loop_max` that tracks `i2c max=` means a read is back on the
loop. Both small means the C3 was not stalling this run: hold several keys at
once and re-run `tdeck_smoke.keyboard()`. `task_stack_free` is the input
task's unused stack, the margin `MOY_INPUT_TASK_STACK` is sized from.

| what you see | what it means |
|---|---|
| `RAW MODE UNSUPPORTED` | C3 firmware older than 2025-06-12 ignored `0x03`. The driver stuck the session back on ASCII + the hold latch, which is correct — but hold-to-move will stall. Flash `T-Keyboard_..._250620.bin` |
| phase 2 lights no buttons | the matrix decode: `native/moy_input/moy_kbd.c`'s `RAW_KEYS` table maps (byte, bit) → key |
| the bar freezes and never resumes | not a stall — a hang. The last serial line names the phase |

The last thing the smoke does is send `0x04`. Skipping that revert is what once
left the keyboard streaming matrix bytes at the code editor, irreversibly,
because nothing re-sends it.

#### `MODE = "sd"` (stage 4)

**The stage that hangs boards.** The card and the panel share one SPI host, and
every way that goes wrong is silent: the board stops, USB stays enumerated but
dead, no panic to read. So this smoke is built as a *bracket* — every phase
prints before and after, and if the board wedges, the last serial line names
the op that did it.

| the last line you see | what wedged |
|---|---|
| `SD > sync` | the pre-op DMA drain |
| `SD > op` | the SD transaction itself |
| `SD < op` | **the next panel flush** — the shared-bus corruption this whole design exists to avoid. `SD = panel ok` is the line that says it did not happen |

On the glass: a scrolling `SD SMOKE` status list. It checks that `moy_lcd` and
`moybyte_sd` agree about the host id and CS pin (a drifted constant would be a
hang with no message), mounts, prints the card size and `/sd` listing, and then
runs **ten write / flush / read / flush rounds of 4KB**, verifying the bytes
every round. One clean write proves nothing — bus and DMA corruption is
cumulative, and the documented failure mode is "the write lands, then a *later*
flush freezes". It finishes with a burst of 60 back-to-back flushes for the
same reason.

```
Moybyte sd: sectors=NNNNNNN (NNNNMB) root=[...]
SD > sync   (write 1/10)
SD > op     (write 1/10)
SD < op     (write 1/10) NNms
SD = panel ok (write 1/10)
...
Moybyte sd: 60 post-session flushes in NNNms (N.Nms each)
Moybyte sd: rounds=10 bad=0 write_max=NNms read_max=NNms
```

**With no card in the slot** the mount fails, and the smoke deliberately keeps
going: it flushes the panel and reports `SD = panel ok after a failed mount`.
That is a real check, not politeness — `moy_sd.up()` calls `sdspi_host_deinit()`
on a failed attach, which is the one teardown in this design, and it must not
poison the bus.

The card is left **mounted** at `/sd` when the smoke returns. That is
deliberate: `with_sd_live` attaches once and keeps the device resident for the
session, because tearing it down between ops is what corrupts the bus.

**Card format.** FAT12/16/32 and exFAT both mount: a card over 32GB ships
exFAT, which an esp32 build without `MICROPY_FATFS_EXFAT` (`mpconfigboard.h`)
refuses with ENODEV. The card behind `moy_sd` is a block device `vfs.mount`
hands to FatFS like any other, so the define is the whole of it. The volume
is the store's own (`moy_store.card`, `native/moy_store/moy_card.c`): its
FATFS over a C block device that keeps a cache of single-sector reads, the
directory and FAT sectors every path lookup reads again, and a write drops
the sectors it covers before it is issued. The mount is
`moybyte_sd`'s and not `device/card_store.py`'s (the P4s' and the Guition S3's):
`card_store.mount` calls `deinit()` on a card whose mount failed, which here
would be a teardown after the attach.

#### `MODE = "audio"` (stage 5)

The speaker is a MAX98357 class-D amp on I2S: BCK GPIO 7, WS GPIO 5, DOUT
GPIO 6 (board.toml's `speaker` row, from LilyGO's `I2SPlay`
example). I2S is its own peripheral, not the SPI host the panel and the card
share, so audio takes no part in the bus rules below. The amp sits behind the
board power rail with the panel (`BOARD_POWERON`, GPIO 10, driven high at
boot), and it has no enable, SD-mode or gain pin; the ES7210 on the board is
the microphone. So a panel that lights means the amp is powered, and silence is
the output's start or its feed. The feed is the kernel's core-1 task, paced by
the DMA drain (`native/moy_audio/moy_aud_out.c`'s header); nothing in the frame
loop writes samples.

A rising four-note phrase, the three starter SFX (coin / jump / thud), five
seconds of music 0, then the first SFX at the console's level 0.

**But the verdict is a number, not the sound.** "I hear nothing" has at least
four causes — no native module, no I2S channel, a synth producing silence, or
an amp that is not wired — and an ear cannot tell them apart. So every step
reports `moy_audio.stats()[1]`, the frames the I2S peripheral has actually
**accepted**, which is the last thing measurable on this side of the wire:

```
Moybyte audio: out=1 () rate=22050 bank sfx=3 music=1
Moybyte audio: beep 262    350ms frames=7717 measured=22048Hz (nominal 22050)
Moybyte audio: VERDICT the peripheral consumes at the nominal rate.
```

| the number | what it means |
|---|---|
| ~22050 Hz | the synth renders and the peripheral consumes. Silence past this point is the **amp or its wiring**, not the firmware |
| flat / `frames=0` | nothing is feeding I2S. The `out=` line says whether the kernel's output started and, if not, why |
| a *wrong* rate | the clock. By ear this is just "sounds a bit off"; by number it is unambiguous |
| `moy_audio ABSENT` | the usermod is not in this image. That is silence **by design** (#97) — the Python fallback synth died with moycore stage 0 |

The `vol 0` step is there for the same reason: master 0 must silence the amp
while the peripheral **keeps** taking frames, which is exactly the pair of facts
a counter can show and an ear cannot.

The bank is `AudioBank.default()`, so this needs no card and no cart. The
feeder task keeps running after the smoke returns — `moy_audio.audio_stop()`
from the REPL stops it.

#### `MODE = "desktop"` (stage 6) — the console

The real thing: `moy_runtime.run_desktop()` over the shared boot spine
(`runtime/boot/device_boot.py`), the shared `console.Workstation`, carts on SD, Lua
carts through `moycore`, OTA, and the browser console its image names.

Boot is the same sequence every console board runs, because it is the same
code. What you should see:

1. serial says `Moybyte boot: starting`, the panel lights on the **boot splash**
   with a progress bar (a first boot writes every built-in cartridge to SD
   before anything else composes — that wait is what the bar is for);
2. `Moybyte boot: loading cartridges N/M` climbing;
3. `Moybyte loaded N carts from SD`, then `lua runtime ON (moycore)`;
4. the **launcher**, and `Moybyte first frame in NNNms`.

Then it is the console: tap a cart to play it, tap the Mic key for the pause menu
and its Quit to leave a game, the ≡ menu and Settings work, the Editor's seven tabs work.

| what you see | what it means |
|---|---|
| splash, then `using built-in carts` | SD did not mount. Run `MODE = "sd"` — it will say why, in a bracket |
| splash forever, no launcher | read the last `boot:` line; it names the step |
| launcher, but no sound | stage 5 answers this with a number, not an ear |
| `lua runtime ABSENT` | `moycore` is not in the image; Lua carts open the runtime-missing panel, which is the designed floor |
| `wasm runtime ABSENT` | `moycore` has no `moy_wasm` engine beside it in the image; compiled (`"runtime": "wasm"`) carts open the same panel |

---

## The light, the battery and the GPS

The pins are the vendor's (`examples/UnitTest/utilities.h` in
Xinyuan-LilyGO/T-Deck); the protocols are its examples'.

- **The backlight (GPIO42) is a pulse-stepped LED driver, not a PWM input**
  (`UnitTest.ino`'s `setBrightness`): held low over 2.5 ms it is off, raised
  from off it comes up at the top of 16 steps, and each short low pulse steps
  it down one, wrapping from the bottom to the top. `moy_lcd_kbacklight` takes
  the kernel's level (0 off, 255 full) to the nearest step at or above it, and
  `moy_lcd.backlight()` answers the step it holds. Settings' Brightness is the
  idle ladder's top (`IdleLadder.brightness`), and the ladder's dim rung is a
  real dim here.
- **The battery is read on GPIO4** (`BOARD_BAT_ADC`), the cell behind a
  100k/100k divider, through `device/battery.py` into the console's
  `battery_level`. There is no charge-status line, so on USB the level reads
  the charger's voltage, not the cell's resting one.
- **The GPS is on UART0**: `BOARD_GPS_TX_PIN` 43 (U0TXD, to the module's RX) and
  `BOARD_GPS_RX_PIN` 44 (U0RXD, from the module's TX). These are the Grove
  connector's pins, which the T-Deck Plus gives to its GPS, so its Grove port
  is not free. The vendor's `GPSShield.ino` opens it at 9600 baud 8N1 for an
  L76K and at 38400 for a u-blox M10Q, the two modules the board has shipped
  with. Nothing in the console drives it yet; the module talks into U0RXD
  whenever the board's power rail (GPIO10) is up.

## USB host

Settings' USB gamepad (`docs/controllers.md`) runs the USB host on this
port, its PHY taken from USB-Serial/JTAG while the mode is on
(`native/moy_usb/moy_usb.h`, THE DEV CHANNEL'S PORT): the dev channel is
gone as with the USB drive (below), and comes back when the mode is turned
off or the board restarts.

**The port cannot power a device.** The vendor's schematic
(`schematic/schematic.pdf` in Xinyuan-LilyGO/T-Deck, Altium, 2023-06-01; the
Plus is that board with a GPS module, whose own schematics in the same folder
are the module alone) has no boost converter and no switch onto VBUS: the
Type-C's VBUS feeds the TP4065B linear charger (the cell) and the SY8089
buck (3.3 V), the cell reaches the rail through the SI2301/SI2307 power path,
and CC1/CC2 carry 5.1 kΩ to ground, so the port is a sink only. A pad on it
gets 5 V only from a powered OTG adapter (one with a charging input, which
then powers the board too) or a powered USB hub (the host takes one:
`CONFIG_USB_HOST_HUBS_SUPPORTED`); the console has no switch to drive
(`moy_usb.vbus()` answers None). Settings says so under the switch, and
while the mode is on what the port holds (`runtime/system/usb_gamepad.py`,
THE STATUS LINE), each change a line of the System log.

## The pins and the expansion header

Every GPIO pad of this ESP32-S3 is wired, and `board.toml`'s `[hardware]`
holds each one's row (`docs/os_2026-11/hardware.md` §1), from the vendor's
`utilities.h`: SPI2 (the panel, the SD card and the radio's CS), I2C0 (the
keyboard with its interrupt on GPIO46, and the touch), the trackball, the
speaker, the power rail, the backlight, the battery, the SX1262's reset,
busy and DIO1 (17, 13, 45), the ES7210 mic (MCLK 48, LRCK 21, SCK 47,
DIN 14), the GPS on UART0, USB, and the quad flash and octal PSRAM. The one
expansion connector is the Grove port, UART0 on 43/44, which the T-Deck Plus
gives to its GPS. So the board has no free GPIO and no `lease` row: its
hardware reaches apps only through device APIs.

## The serial dev channel

The console answers line commands on its USB serial through the one
`runtime/boot/dev_channel.py` every board constructs; the on-glass suite
(`tests/glass`) and `tools/board.py` drive it. TX always streamed. RX takes three changes that
are only sufficient TOGETHER (#201, 2026-08-16), each measured as a failure on
its own:

1. `MICROPY_HW_ENABLE_USBDEV (0)` — `MICROPY_HW_USB_CDC = USBDEV` forces
   `MICROPY_HW_ESP_USB_SERIAL_JTAG` to 0 on the S3 (`SOC_USB_OTG_PERIPH_NUM ==
   1`), compiling out the ISR that fills `stdin_ringbuf`. It also gives
   MicroPython its own TX.
2. USB-Serial/JTAG as the **PRIMARY** ESP-IDF console. A SECONDARY console is
   output-only by design.
3. `MICROPY_HW_ENABLE_UART_REPL (0)` — UART0 shared the ring buffer, and its
   RX pin is the GPS module's TX line (below), so what arrives there reads as
   typed input: UART0 was where every `SERIAL rx=1` stray byte came from.

(2) alone HANGS the board: with USBDEV still on, `mp_hal_stdout_tx_strn` falls
through to IDF's blocking primary console. It needs (1)'s non-blocking
`usb_serial_jtag_tx_strn`, which latches `terminal_connected = false` once a
full FIFO has had no IN token from the host for 3 ms (a closed port asks
nothing; `moybyte_mpy_usj_tx` in `tools/esp32_build_lib.sh`) or no room for
200 ms.

`nm` is what settled it. The image recorded as having dead RX linked
`tud_cdc_rx_cb` but neither `tusb_init` nor `usb_serial_jtag_isr_handler`, and
bound stdin to `uart_stdout_init` on U0RXD — the GPS module's TX line (above),
not a host's — so bytes written to the enumerated interface were accepted by the
host stack and dropped. Both explanations recorded before that were wrong: "the USB-CDC
stack has no at-arrival interrupt-char scan" (`tud_cdc_rx_cb` is linked and
scans) and micropython#18581's "CDC only initialises at the REPL" (true of CDC,
not the reason). The lvgl_micropython fork could not be fixed this way: its
`MOYBYTE_REPL=jtag` mode had three independent bugs (the deletion commit
documents them), and with all three fixed it booted and printed but took no
input on an identical console config and identical linked symbols. The fork
was deleted on 2026-08-17 — a verdict, not a TODO.

**Do NOT use the USB product id as the RX tell.** A working board enumerates
`303a:1001`, the USB-Serial/JTAG peripheral doing its job; `303a:4001` is
TinyUSB CDC, the arrangement that does NOT take input here.

**Settings' USB drive and USB gamepad take the channel while on.** USB
gamepad's is the USB host's (USB host, above): the console turns it off from
Settings or at a restart, and nothing else does.
**The drive.** It switches the
S3's one internal PHY from USB-Serial/JTAG to the OTG controller, and the
card enumerates as a drive (`303a:4008`, native/moy_usbdisk): no dev channel,
no console, no esptool reset until it is turned off on the glass, the
computer lets the card go (an eject, `udisksctl power-off`, the cable out),
or no computer has configured it for 30 s (the driver's own timeout, which
needs no VM), when the PHY switches back and `303a:1001` returns.
A restart switches back first, the image's start puts the PHY on
USB-Serial/JTAG before anything prints, and the trackball-in power-on below
reaches the ROM loader either way. A tool that drives the board has to turn
it off itself: `udisksctl unmount` and `udisksctl power-off` on the
drive, which need no root.

The channel never calls `readline()`: it registers `select.POLLIN` only (a bare
`register()` is truthy forever, because `mphalport.c` grants `POLL_WR`
unconditionally), reads one byte at a time after `poll` reports it, and counts
what it swallowed — the diag tick prints, under PERF DIAG, `SERIAL rx=N
lines=N dropped=N partial=N raw=N`, and `rx` climbing on an idle board with `lines=0` means
something is injecting bytes into stdin.

**Flashing.** `write_flash`'s own trailing reset does not start the app; a
separate `esptool --before default_reset --after hard_reset` does, so no human
reset is needed (`tools/board.py tdeck flash` resets once through esptool when
the desk does not come up). A board wedged for esptool connects with `--before
usb_reset`, which `[flash]` declares. The ROM loader by hand — **hold the
trackball in (it is GPIO0) while powering on** — is the recovery when an image
wedges the USB device. **Serial reads are unreliable ACROSS a reset**: the
device node is torn down under an open handle, so a reader that opens too
early sees zero bytes and looks exactly like a dead board (three "the board is
silent" conclusions in one session were this). Attach after the boot settles.

### The commands

Whole lines, one per newline; `tools/board.py tdeck …` sends them with this
board's line state and reads the reply. `DevChannel.run` is the list of
record; the everyday ones:

| command | what it does |
|---|---|
| `state` | one-line JSON: screen / frames / cart / stack / settings scroll / wifi / app claims |
| `tap <x> <y>` | a synthetic tap at canvas coords, through the real pointer feed |
| `tap <name>` | tap a named bar button (any `ws.layout.<name>_btn` rect) |
| `run [name]` | select the first cart whose title matches, and run it |
| `diag 0\|1` | the diagnostic frame-eaters (`perf_capture` + the FPS chip) |
| `steady 0\|1` | the tick model's STEADY / FREE knob (#217; `skip`/`gov` decline and name it) |
| `mem` | a forced collect, then the live/free split |
| `py <code>` | eval/exec one line against the LIVE console (`ws`, `wm`, `pointer` in scope) |
| `recv <n> <window> [rate=<baud>] <path>` | take `n` RAW bytes off stdin into `<path>.new`, acking every `window` (`rate=` is the Waveshare P4's) |
| `quit` | leave the desktop for the REPL, cleanly |

**`recv` leaves the line discipline**, and it is the only cart-push transport
`tools/push_cart.py` has, so an image without the command is refused rather
than served slowly. On this board it is the easy half: the USB-Serial/JTAG ISR
only drains what the stdin ring has room for, so the endpoint stalls and the
HOST blocks -- real flow control, which is why this board's `[serial] window`
is far larger than the Waveshare P4's, where the board's ack is the only
backpressure there is.

The parts that are the same on every board: the payload is read off the
stdin ring from C in blocks (`native/moy_serial`), never through the TEXT
stdin, which rewrites CR as it goes; the transfer runs with
`micropython.kbd_intr(-1)`, because `tud_cdc_rx_cb`/`usb_serial_jtag.c`
swallow a byte equal to the interrupt char -- and CDC's copy *empties the ring*
when it hits one; each window is acked before its file write, so the next one
is on its way while the store writes; the whole transfer is one session of the
console's storage gate, because this card shares the panel's SPI host; the
board hashes the file by READING IT BACK; and a host that stops mid-window is
offered the window back after `RECV_IDLE_MS` and abandoned after
`RECV_DEAD_WINDOWS` empty ones, with the `.new` removed.


---

## What is here

```
boards/MOYBYTE_TDECK/   out-of-tree board definition + the OTA partition table
board.toml              WHICH modules cross, and why (tools/board_config.py)
native/moy_lcd/         the ST7789 SPI panel backend (this board's moy_dsi)
native/.staged/         shared native modules, copied from the repo-root native/ (gitignored)
modules/                board-authored: boot/main/moybyte_shell/tdeck_smoke
                        + everything board.toml stages (gitignored)
build.sh                clone -> patch -> stage -> freeze -> build -> collect
```

The board-authored modules, and what each is for:

- `moybyte_shell.py` — boot and `main()`: ONE `MODE` string over the shared
  ladder in `device/boot_shell.py`. This board declares its name, its six-stage
  `MODES` and `tdeck_smoke` as its smoke module, and nothing else. The
  benchmark harness is the #63 `MOYBYTE_BENCH=1` build.
- `moy_runtime.py` — this board's hardware half of `run_desktop()` and nothing
  else: the panel bring-up, the input trio, the SD/panel bus gate and the serial
  channel, over the shared boot spine (`device_boot.DeviceBoot`) and the kernel's frame loop.
  `DeviceCanvas`, `make_api`, `TrackBall`/`Touch` and the seed roster are
  imports from the shared device tier, and the console itself is staged from
  `runtime/` with the device `make_api` and store injected into
  `console.Workstation`.
- `native/moy_lcd/` under the kernel's `moy_glass.BandedCompositor` — the
  panel: the compositor is the ping-pong in C (`native/moy_glass/moy_present.h`)
  with the `bounce_stats`/`pump_last_us` meters, the `async_flush`/
  `layer_copy_async` levers are `moy_runtime.py`'s, and `moy_lcd` owns the
  ST7789, the banded flush and the `kick`/`drain` protocol (below).

### `board.toml` — where the module list lives

`build.sh` contains no `cp runtime/*.py` line and must never grow one. What
crosses is declared in `board.toml` and staged by `tools/board_config.py`, the
same mechanism every board uses, from two sources with two deliberately
different strategies:

| source | strategy | why |
|---|---|---|
| `runtime/` | **denylist** | a shared tree's default answer is "yes, this crosses", so what needs writing down is the exclusions, each with a reason. |
| `device/` | **allowlist** | the shared device tier; each board names the pieces it actually drives (this board has no BLE, the P4s no `moybyte_sd` -- their card is `card_store.py` -- and no I2S), so the difference is written down instead of frozen by accident. |

The stager also prunes: the frozen manifest freezes the whole `modules/`
directory, and that directory is gitignored, so an unstaged module would
otherwise stay in the image forever. A **tracked** file there is board-authored
and never pruned — which is why a new board module has to be whitelisted in
`.gitignore` as well.

### `native/moy_lcd` — why a panel module at all

The P4 scans a PSRAM framebuffer continuously (MIPI-DSI, DPI mode, no per-frame
transfer). The T-Deck has to PUSH 320×240 RGB565 down SPI every frame, so the
work LVGL and `lcd_bus` used to do has to live somewhere. Since 2026-08-21 it
lives in TWO files: `native/moy_flush` (shared with the Guition — the frame
state machine, the core-0 feeder, the two internal-SRAM bounce slots and their
pacing, the semaphore handoff and the PUMP/stats meters) and `moy_lcd` itself,
which keeps the ST7789/esp_lcd transport and supplies the engine's three hooks.
Read `moy_flush.h` for the concurrency; three things in `moy_lcd` are
load-bearing:

**IDF's own ST7789 driver is not enough.** `esp_lcd_panel_init()` sends exactly
`SLPOUT` / `MADCTL` / `COLMOD`, and `esp_lcd_new_panel_st7789()` has no
`init_cmds` / `vendor_config` hook to extend it. Porch, gate/VCOM/power control,
the two 14-byte gamma curves and `INVON` therefore go out as our own
`esp_lcd_panel_io_tx_param()` calls afterwards, with `DISPON` via
`esp_lcd_panel_disp_on_off()`. The register values are the ones already proven on
this glass, transcribed from the fork's `_st7789_init.py` (MIT — see
THIRD_PARTY.md); its `import lvgl` was only for orientation constants, resolved
here into one MADCTL byte.

**The panel DMA only ever reads internal SRAM.** The frame ships as 48-row bands
memcpy'd PSRAM → one of two internal DMA bounce buffers. That is the #66 design
and it is here from the start: heavy PSRAM traffic during a PSRAM-sourced
transfer starves the SPI FIFO and clocks out garbage rows, and a PSRAM-direct
transfer would additionally need the `spi_master` patch the fork build carries.

**Only the first band carries a command.** Bands 2..N go out with `lcd_cmd = -1`
— no command phase at all — into a window armed once with CASET/RASET. This is
what "a full-screen flush must be a single `tx_color`" is really about: it is
re-issuing a command mid-stream that glitches rows at the command→data boundary,
and esp_lcd blocks on a drained queue before any command.

**The flush OVERLAPS the next frame's render** (2026-08-16). 320×240×2 =
153,600 B is ~17 ms on this bus, and paid synchronously it caps the loop near
58 fps before a pixel is drawn, which is exactly what the first console build
measured against the fork on the same glass ("What it costs" above; current
numbers are #66's).

So `moy_lcd`'s one blocking `show()` is a three-verb split, and it is the
fork's strategy, not a new one:

* **`kick(n)`** arms the window, resets the band bookkeeping, copies + queues the
  first `BOUNCE_SLOTS` bands (~6.8 ms of transfer buffered) and **returns**;
* **`pump()`** copies + queues every band whose bounce slot has since freed —
  ~0.8 ms each, and non-blocking *only because* of the no-acquire patch below;
* **`drain()`** finishes feeding and waits out the tail. It runs at the top of
  the next `flush()`, where the render that just happened has already hidden
  most of it, and before every SD op.

`show(n)` survives as `kick` + `drain` in one call: the bring-up smokes want one
number and no ping-pong reasoning.

**Two feeders call `pump()`, and both are needed.** A 2 ms `machine.Timer`
(esp32 timers schedule through `mp_sched`, so the callback lands between
bytecodes — the only feeder during a cart's long Python `_update`), and the
`pump_if_pending` poke `DeviceCanvas` makes after each big native draw op (the
soft timer **cannot** fire while the interpreter sits inside one 15 ms C fill;
that measured as `PUMP idle=2-6ms` of starved SPI on the fork). On a gated
canvas `moy_gfx`'s own draw context upcalls it every `GATE_PUMP_EVERY` ops.

Both are optimisations of *when* bands are fed. If the timer never starts and
every poke is missed, `drain()` feeds them all and the flush is simply
serialised again — the pre-overlap cost, **never a glitch**: the front buffer is
immutable while it ships, so the bands are tear-free by construction.

`sync()` is consequently **real now**, not a formality, and it is called from
three places that all needed it:

* `run_desktop._with_sd_synced`, before every SD session — the card shares this
  SPI host and the continuation bands deliberately do not hold the bus lock;
* **the idle-band drain** in the desktop loop — `console.frame()`'s redraw gate
  returns *before* `comp.flush()` on a frame that changes nothing, so a UI that
  goes quiet one frame after a paint would leave that frame partly on the glass
  with the 2 ms timer as the only thing finishing it. This is the fork's line
  (`device_boot`'s docstring even names it as a step that stays per-board) and
  it was missing here;
* **before the first backlight**, in `DeviceBoot.note` and `tdeck_smoke.panel`.
  #45 turns the backlight on only once a frame has been composed *and flushed* —
  but with an overlapping flush, "flushed" stopped meaning "on the glass", and
  the bottom of the first frame would have been lit as power-on GRAM noise.

*Why ~45 fps and not the fork's 51–54:* the two builds' `draw=` differ by ~3 ms
independently of the flush (26–27 fps at `flush=17` implies ~20 ms of draw,
against the fork's ~17). The overlap makes the frame `max(render, transfer)`, so
what is left is a render-side gap. **The next section names it.**

### The render-side gap is the PSRAM clock, and it is arithmetic

The overlap landed (owner's board, 2026-08-16): `flush=` **16.8–20.2 → 2–4 ms**,
and the `PUMP` line appeared reading `pump=3.25 idle=1.93 gaps=1 feed=15.87
bands=5 fold=0`. On the Bench cart the mainline then sits at or above the fork on
every phase. What did not close is one cart-side number. Same cart (Brick Siege),
same night, each board's own `DRAWBRK`:

```
fork      logic=1.50  render=11.79 (bg=4.06)  audio=0.17  chrome=3.53   -> 51-54 fps
mainline  logic=2.00  render=13.92 (bg=5.99)  audio=0.17  chrome=3.54   -> ~40 fps
```

Chrome is identical, flush is identical, and **`bg=` accounts for the whole of
`render=`**: 11.79 − 4.06 = 7.73 against 13.92 − 5.99 = 7.93. The non-backdrop
render is the same on both builds to within 0.2 ms. So there is exactly one
number to explain, and it is not a lever — it is the bus.

`bg=` is the **declared-backdrop restore** (#172): `background()`'s per-frame
repaint, run by `Player.tick` before the cart's `_draw`. Brick Siege declares
`background(col("dark_blue"))`, a COLOUR — so its restore is `canvas.cls()`, i.e.
`moy_gfx.fill` writing 153,600 B into the PSRAM framebuffer, and nothing else.
Now price it:

| | fork | this build |
|---|---|---|
| `CONFIG_SPIRAM_SPEED` | **120** MHz octal | **80** MHz octal |
| `bg=` (153,600 B fill) | 4.06 ms | 5.99 ms |
| implied write rate | 37.8 MB/s | 25.6 MB/s |
| ratio | | **1.475×**, against a clock ratio of **1.5×** |

Cache geometry is identical between the two builds (32 KB icache / 64 KB dcache /
32 B line — checked in the generated `sdkconfig`, not assumed), the fill kernel
is the same staged `moy_gfx` source at the same `-O3`, and the CPU is 240 MHz on
both. The PSRAM clock is the only systematic difference left, and it predicts the
measurement to 1.5%.

**So the residual was the 120 MHz MSPI row in the lever table below, not the
layer copy** — and that row was TAKEN the same day (`bec713e`): `sdkconfig.board`
runs flash and PSRAM at 120 MHz with the temperature-sensor retune on a 5 s
interval, over `patches/esp_psram_temp_retune_any_vendor.patch` (#169). The
numbers above are therefore a measurement of this board against a build it no
longer is, kept because the arithmetic is what identified the bus as the cause.
The consequence that outlives the lever: any cart whose backdrop is a colour
`background()` or a `cls()` pays a full-screen PSRAM fill every frame, the MSPI
clock sets its price, and no amount of overlap machinery can hide it — the CPU
is the thing waiting.

### The compositor

The kernel's `moy_glass.BandedCompositor` (`native/moy_glass/moy_present.h`,
sprint 3's glass pass) implements the small interface `DeviceCanvas.__init__`
and `moy_runtime.run_desktop` call — `size` / `framebuffer` / `back_buffer` /
`gfx` / `flush` / `sync` — plus the one the diag layer probes for with
`getattr` (`bounce_stats`). No new seam is invented
(`docs/surface_model_v1.md` L5: compositing strategy is the backend's). Its frame
state machine is C over `moy_lcd`'s kernel transport (`moy_lcd_kwait`/`kkick`/
`kship`), the same one the Guition runs over `moy_axs`: the ping-pong, the
drain-swap-kick overlap and the meter forwarding. What is this board's is in
`moy_runtime.py` — the two revert flags — and in `moy_lcd`, whose `sd_guard`
the compositor forwards as `sd_bracket`, and which `moy_lcd.init` also
registers as the store's bus gate (`moy_vol_set_gate`,
`native/moy_store/moy_vol.h`), so a card op made in C — a compiled cart's
files — drains the flush and holds the next one off as the Python session
does. Where the deleted fork's compositor
owned the bounce buffers, the completion counter and the pacing arithmetic in
Python, all of that is C, so a band never crosses the boundary.

**`async_flush=False` is the one-flag fallback.** It restores the blocking
`moy_lcd.show()` path byte-for-byte, and it is how a tear, a glitch or a hang
gets attributed to the overlap in a single reflash.

**The #190 flush-bounce scale fold runs here too**, and its synthesis is C on
the FEEDER — `native/moy_flush/moy_fold`, one body with the Guition's — so no
bounce slot ever crosses into Python. On a small-canvas play frame `blit_game`
snapshots the game rectangle and ARMS instead of compositing, and `queue_band`
synthesizes each band from that snapshot (the bezel colour outside the
viewport, the game rows at integer scale inside) rather than copying the root. Both the 153,600 B
composite and the 153,600 B band read-back of the root disappear; `fold=` on
the PUMP line climbs on every quiet play frame, and a `fold=` that stops
climbing is the symptom of something disarming. **The snapshot itself rides
the GDMA engine since 2026-09-08** (`moy_fold_arm_snap`): a p8 canvas's 32 KB
cost the VM 1.1 ms a frame as a memcpy through the write-allocate cache, and
a native 320x240 cart copies nothing here (its canvas IS the glass) -- the
DMA lands before the cart's next tick, `sync_back` fences it, and `snap=` on
the PUMP line climbs with `fold=`.

The **game window** is the Guition's alone — shipping the game rect by itself
needs a panel whose GRAM keeps the bezels and a per-frame window arm, and this
flush arms the full frame every time. So the fold buys PSRAM traffic here, not
wire time. `moy_lcd.fold_test(n)` is the eyes-free proof on glass
(paint the reference composite into fb `n` with a fold armed; 0 = byte-identical
to the path it replaced), and `tests/test_flush_fold.py` runs the same claim
off a board against `moy_fold_composite`.

---

## The fork patches, re-solved

`build.sh` applies them marker-guarded, so a warm `.build` re-patches nothing.

| patch | how it is solved here | which stage needs it |
|---|---|---|
| **REPR_C unboxed floats** (#66) | guarded `sed` on MicroPython's own `mpconfigport.h` (in the cloned upstream under `.build/`, not a file of ours) — its `MICROPY_OBJ_REPR` line, and the build **fails loudly** if the line has changed shape. A sed rather than the fork's context diff, so it survives the line moving between MicroPython releases. Verified in the built tree. | None strictly — but it is free, it changes object layout so it must be settled early, and every image here was compiled and linked with it |
| **esp_lcd `tx_color` no-acquire** (#66) | the fork's `.patch` file, applied to the ESP-IDF tree (idempotent; the shared checkout usually has it already from the fork build) | **The overlap.** Without it every continuation band calls `spi_device_acquire_bus`, which waits for the device's in-flight DMA — so `pump()` would block on the previous band and the flush would be serialized again, just spelled differently. Confirmed compiled in: `panel_io_spi_tx_color` branches on the sign of `lcd_cmd` around both the acquire and the release |

The fork's third, the #69 I2C GIL release, retired with the Python input
poller it served (2026-10-07): the keyboard and the GT911 are the kernel's,
passed on its input task, and nothing opens a `machine.I2C`. A third rides
along, the same one the P4 build reuses: **native-code-free**
(#66), which lets a cart-compile miss reclaim the `@micropython.native` exec
arena instead of growing it until soft reset. And one this tree adds to the
component manager's copy of espressif/mdns, `moybyte_patch_mdns_psram`: the
responder's scratch is a PSRAM block while it serves `<name>.local` for SSH,
not internal .bss for the whole power-on, and its task's stack is PSRAM.

---

## What the fork tunes that this build does not (yet)

Deliberate. Each is a lever with a recorded verdict, and each should be turned on
with an A/B rather than inherited.

| lever | fork | here | why |
|---|---|---|---|
| cache geometry (#63) | 32KB icache / 64KB dcache / 32B line | **same** | pure win, already proven on this board; costs 48KB internal SRAM |
| flash + PSRAM at 120MHz (#66/#169) | on, plus a vendor-gate patch | **on** (`bec713e`), with the temperature retune | it was the last cart-side gap — Brick Siege's whole `bg=` difference was a 153,600 B PSRAM fill at 2/3 the clock, measured to within 1.5% of the clock ratio (see "the render-side gap is the PSRAM clock" above). It is an EXPERIMENTAL IDF feature whose failure mode is random faults ~20 °C from boot temperature, so it ships WITH `CONFIG_SPIRAM_TIMING_TUNING_POINT_VIA_TEMPERATURE_SENSOR` and the vendor-gate patch that keeps that option from aborting this board's boot; the five flags move together or not at all (`sdkconfig.board` says which) |
| `-O3` on moy_gfx (#77) | on (Brick Siege 33→51 fps) | inherited | it is a pragma inside the shared `moy_gfx` source, so it comes with the staged module |
| async flush + pump (#40/#43/#66) | on | **on** (2026-08-16) | ported — see the flush section above. Was the biggest single lever here; `async_flush=False` on the `BandedCompositor` in `moy_runtime.py` reverts it |
| GDMA async layer copy (#54 St.2 / #63) | on | **on** (2026-08-16) | `layer_copy_async=True` on the system canvas `run_desktop` builds (`moy_runtime.py`), which the spine's game canvases take; on on the other S3 boards with a display too. Safe here for the reason the fork is safe: the 2026-07-03 verdict was about a GDMA blit starving a panel DMA that read PSRAM *directly*, and `moy_lcd`'s only ever reads internal SRAM — on both flush paths, since `show()` is `kick`+`drain`. **It does NOT close the gap above and was never going to**: it is armed only for a screen-wide layer at `cam_x == 0`, so a world wider than the screen (the Bench carts' scroll phase, 512 px) keeps the sync `blit_window`, and Brick Siege has no layer at all. It pays on letter_blitz and sakura_lua, where the fork measured 7 ms → 0.04 ms. The copy and the fill of a declared colour share one GDMA pair (`native/moy_gfx/moy_gfx_dma.h`), which leaves the others to the panel, the speaker and the microphone |
| PSRAM-direct DMA (`spi_master` patch, #43) | on | **off** | the SRAM-bounce path makes it unnecessary and it is the riskier of the two |

---

## Hard constraints this port inherits

Every one of these was learned by hanging or bricking a board.
`.claude/rules/boards.md` is the authority; what follows is how they land in
*this* tree.

- **SD shares SPI2 with the panel.** `moy_lcd.init()` runs `spi_bus_initialize()`
  once and never tears it down. Nothing may touch SD before it, nor before
  the power rail it raises (GPIO 10) has settled: `moy_sd`'s bring-up waits
  out the rest of the rail's 400 ms (`moy_lcd_rail_settled`), however soon
  after the panel the VM's boot or the recovery floor asks for it. The SD card
  attaches to the already-initialised host through `moy_sd`
  (`sdspi_host_init_device`, no bus re-init), never `machine.SDCard`; no SD
  device may be torn down between ops; and no panel flush may overlap an SD
  session — which is why `sync()` exists, and why it stopped being a formality
  the moment the flush started outliving its call. The continuation bands
  deliberately do **not** hold the SPI bus lock (that is the no-acquire patch),
  so nothing but `sync()` keeps an SD transaction off a live panel DMA.
  **One exception, and it is not ours:** `DeviceBoot.load_carts` opens ONE
  `with_sd_live` session around the whole seed+scan and repaints the progress
  bar *inside* it (`DeviceBoot.note` → `comp.flush()`, once per cart), so a
  first boot genuinely interleaves panel bands with SD writes. The boards rule
  states the no-flush-in-session rule absolutely, and **the fork build
  has been violating it in this exact place for as long as it has had the async
  flush** — `moy_runtime` passes a bare `with_sd_live`, not the synced wrapper,
  and it works on glass. So this build matching it is not a new risk; before
  this commit the mainline was merely *safer* than what ships, because its
  blocking flush could not overlap anything. If a first boot wedges with
  `SD > op` as the last serial line, this is the first place to look, and
  `async_flush=False` is the test.
  The LoRa radio, the host's third device, takes neither route: its driver
  (`native/moy_net/moy_lora.c`) adds it to the live host after the panel and
  wraps every transaction in the flush's band-gap gate
  (`native/moy_flush/moy_flush.h`), which stops the feeder queuing bands and
  lets the queued ones finish before the radio's command goes out.
  The cover prefetch is not one of them: `CoverCache._src_load` reads a cart's
  `cover.png` off `/sd` on idle frames through `ws.with_sd`, like every other
  store read (`tests/test_cover_pipeline.py` pins the gate).
  Worth being honest about the size of this risk rather than repeating the
  folklore: what the boards rule records as having actually hung boards is
  `sdspi_host_deinit` between ops and re-creating a `Pin` on `TFT_CS` —
  *teardown*, not concurrency. Two devices transacting on one host is what
  `spi_master`'s bus lock is for, and it is what the fork relied on for
  months. And interleaving is *architecturally* fine on SPI: every band is its
  own transaction with CS released at the end, so a card transfer slotted
  between two bands is latched by the card alone, and the ST7789 — mid-RAMWR
  with its CS high — ignores it. What the no-acquire patch really changes is
  that the panel no longer *excludes* the card for the duration of a frame:
  ordering becomes per-transaction arbitration by the bus lock instead of a held
  lock. `sync()` is how exclusion is restored where this project's rule wants
  it, and it is cheap, so the places that already call it should keep doing so.
- **Do not re-create a `Pin` on `TFT_CS` (12) or `SD_CS` (39) once a driver owns
  them.** `moy_lcd.init()` parks them high *before* the bus exists, which is what
  the fork's `tdeck_board.init_board_pins` does; it is reconfiguring them
  afterwards that corrupts the shared bus and silent-hangs the next flush.
- **The card is told to speak SPI before the panel's first pixel.** A card
  powers up in SD mode, where its chip select means nothing and MOSI is its
  command line, so the panel's traffic reaches it as commands. It initialised
  after that and stuck at the next software restart, each time, where the boot
  animation was that traffic (2026-12-26). The bring-up sends it
  GO_IDLE_STATE inside the panel's reset wait (`native/moy_sd`'s THE CARD'S
  FIRST WORD), and so does the installer's.
- **A card stuck in its init comes back only with its power.** The card is on
  the board power rail (GPIO 10), but the bus's lines hold it up through their
  pads while they are high, so the rail held low alone keeps its state for
  seconds, and a panic's CPU reset keeps every line where it was. A card that
  answers CMD0 and CMD8 and never leaves idle on ACMD41 (`send_op_cond` 0x107)
  is first given the bus's unstick, then a restart whose panel bring-up cuts
  the rail with every line of the bus low before it raises it
  (`native/moy_lcd`'s THE CARD'S POWER, `native/moy_sd`'s THE STUCK CARD). The
  boot that took the cut asks for no other. The installer takes the cut at every
  start of its own: the OS that restarted into it may be one that leaves its
  card stuck, as v0.26 does.
- **The panel's 80 MHz goes through the GPIO matrix, unclamped.** None of
  MOSI(41)/SCK(40)/MISO(38) are the S3's IOMUX-native FSPI pins, so every
  signal routes through the matrix; a write-only bus has no read timing for its
  delay to break, and nothing clamps the clock. A panel that cannot take it
  shows black, as the CoreS3's ILI9342C did (2026-11-27, `native/moy_lcd`).
- **The keyboard has two modes, and every surface reads the matrix.** It is
  a separate ESP32-C3 at I2C 0x55 (its firmware is in
  `firmware/lilygo_t_deck_plus_reference/examples/Keyboard_ESP32C3`, an
  UNTRACKED vendor tree a fresh checkout does not have; THIRD_PARTY.md's scope
  note says why). In its default mode it returns clean 1-byte ASCII (shift,
  sym and digits resolved on the keyboard) but reports each key ONCE on the
  press edge with no autorepeat, and it sends nothing for a bare Mic. In
  raw-matrix mode (`0x03`, `LILYGO_KB_MODE_RAW_CMD`) it streams the full key
  matrix every read, and the driver (`native/moy_input/moy_kbd.c`) decodes
  it: `RAW_KEYS` carries the whole keyboard as the C3 types it, Sym giving a
  key its symbol and Shift a letter its capital. A game reads the held key
  and its buttons (true hold-to-move); a text surface (`input.text_mode`)
  gets each key's press edge as one typed byte, as the ASCII mode types,
  with no letter a button, and the key typed last, while it is down, as its
  source's typing level, which the input table repeats for the console's
  text surfaces (`moy_input.h` REPEAT; a cart's `key()` never sees a
  repeat); Sym tapped alone on a text surface is Ctrl+Space, which types
  nothing and opens the Code tab's completion list (`moy_kbd.c`'s THE SYM
  TAP); and every surface sees Mic, the console's key,
  which is why a text surface reads the matrix too (a field's Cancel is
  Mic, owner call 2026-10-18, `docs/history/ui_api_2026-10.md`). The home takes its
  verb letters (C, N, Y, X, F) and Search's `/` (Sym+G, the symbol printed
  on that key) from it, and a game its `key()`. W A S D are the directions
  beside the trackball wherever letters do not type — the home, lists,
  grids, menus, popovers, dialog rows — and there they are no letter
  (owner call 2026-10-23, `moy_kbd.c`'s THE MOVE KEYS): only a game
  (`cart_keys`) reads them as both. A roll of the trackball is those
  directions, and its click Enter, on every surface but a running cart, a
  canvas and a caret (`InputRouter.ball`, the "ball" input source;
  `docs/history/ui_api_2026-10.md` says which); mid-roll a step across the roll's
  axis takes a firmer turn, so a roll along the home's row (the system
  button, the tabs, Wi-Fi, the battery and the clock) or the Editor's (the
  system button, the seven tabs, undo, redo, Play, the battery and the
  clock) stays on it (`InputRouter.BALL_TURN`). The hint strips stay up under a tap: they name
  the keyboard's keys until another keyboard is used
  (`docs/history/ui_api_2026-10.md`, Hints). Which mode the keyboard is in is the
  input policy's (`runtime/shell/input_policy.py`): derived each frame from
  the surface holding the keys and applied on change, a menu over a text
  surface taking the keys out of text mode while it shows. A key already
  down when the matrix starts, or when a surface turns to text, types
  nothing until it is pressed again: turning text on seeds every typed-key
  edge with the byte already in `last_key`. The policy's
  `ws.keyboard.set_game_mode(on)` queues a request the input task's next
  pass applies; the driver boots in ASCII and never enables raw by itself,
  and the console asks for it as it attaches the keyboard
  (`InputPolicy.attach_keyboard`). Raw needs keyboard firmware
  **≥ 2025-06-12** (`T-Keyboard_..._250620.bin`): on older firmware the raw
  read sees the stray ASCII byte and keeps the session on the 1-byte + latch
  path (`raw_unsupported`), as `RAW_GAME_MODE = False` on the driver does;
  there a text surface's switch to ASCII is `0x04` (`..._MODE_KEY_CMD`), and
  the driver DRAINS the keyboard after it, because what the C3 hands over at
  the revert was typed while the matrix streamed. The keyboard has no `=`
  `[ ] { } < > %` keys, so the code editor shows an on-screen symbol
  palette; `0x01 <duty>` sets its backlight. `MODE = "keyboard"` is the
  on-glass check (it dumps keys over serial), and the last thing it does is
  send the `0x04` revert.
- **The Mic key is the console's key (owner call, 2026-10-18).** It is the
  `start` button — the pause menu over a fullscreen game, the system menu
  anywhere else (`docs/shell_ux_v1.md` §9a), whose Home row off the home is
  the way out of a surface where K types (the Editor's Code tab) — and
  never reaches a cart;
  inside a text field being typed into it is the field's Cancel, because K
  types a letter there. BACKSPACE is back wherever no text is typed
  (`docs/shell_ux_v1.md` §9), a typed 0x08 at a text surface, where
  Mic+Backspace is back, and `key()` 0x08 in a game, with no hold gesture. What the C3 says
  for Mic, from the vendor firmware (`keyboard[0][6] = NULL`,
  `keyboard_symbol[0][6] = '0'`):
  - **raw matrix (every surface):** d0 bit 6, level state: `start` while
    held, a text surface's included (`moy_kbd_decode_raw`).
  - **ASCII (old keyboard firmware only):** a bare Mic press sets the byte
    0x00, the very byte an idle read returns, so the driver cannot see it.
    Shift+Mic is the byte 0xE0 (NULL − 32) and is `start` (it is never a
    typed key); Sym+Mic is '0'.
- **Serial works both ways during play** — "The serial dev channel" above has
  the three changes RX needed.

---

## Stages

Each is one commit. The commit message says what it adds and what to look for
on glass, so a misbehaviour can be bisected by flashing the last good one.

| # | what | mode | state |
|---|---|---|---|
| 1 | **Panel** — mainline boots, ST7789 comes up, a test pattern lands | `panel` | **on glass 2026-08-16** |
| 2 | **Touch** (GT911, I2C0 @ 0x5D/0x14) + `board.toml` + the whole shared module tree | `touch` | **on glass 2026-08-16** |
| 3 | **Keyboard** (ESP32-C3 @ I2C0 0x55, both modes) + the #69 A/B | `keyboard` | **on glass 2026-08-16** |
| 4 | **SD** — `moy_sd` attach on the live host, the dangerous one | `sd` | **on glass 2026-08-16** |
| 5 | **Audio** — I2S into the MAX98357 via `moy_audio` | `audio` | **on glass 2026-08-16** |
| 6 | **The console** — `run_desktop` over `device_boot`, Lua carts, OTA, the baked web console, the serial dev channel | `desktop` | **on glass 2026-08-16** — worked, at about half the fork's frame rate |
| 7 | **The flush overlap** — `moy_lcd` kick/pump/drain, the 2 ms pump timer, a real `sync()` | `desktop` | **on glass 2026-08-16** — the flush leaves the frame, `PUMP` line present |
| 8 | **The async layer copy** + the `DRAW2` line | `desktop` | `layer_copy_async=True` on the system canvas in `modules/moy_runtime.py` ships; `DRAW2` is its meter |

### Stage 7 — the flush overlap

The overlap landed on the owner's board (2026-08-16): the flush left the frame,
and on the Bench cart the mainline reached the fork on every phase. What did
not close is the cart-side `bg=`, and "the render-side gap is the PSRAM clock"
above is the arithmetic for it. The before-and-after numbers are #66's.

The three readings any future flush change is read against:

* **`raw(... flush=N)`** in `DRAWBRK`/`HITCH`. A flush that still costs the
  whole 153,600 B transfer means `flush()` is not taking the async path
  (`async_flush=False`, or `moy_lcd.kick` missing, or `nfbs == 1`), and the PUMP line
  will be absent to match.
* **`PUMP pump=… idle=… gaps=… feed=… bands=5 fold=0`**, printed on the 3 s
  diag tick under PERF DIAG. Its presence says `comp.bounce_flush` is on, i.e.
  the split path is running; its absence says it is not, and there is no point
  reading anything else. `pump` is five PSRAM-to-SRAM band copies; `fold=`
  climbs while a small-canvas cart plays, because the #190 game fold is this
  board's too (`native/moy_flush/moy_fold`), so a frozen 0 there means
  something disarms it every frame. **`idle`/`gaps` are the diagnosis if fps
  disappoints**: `idle≈0 gaps=0` means the feeders keep up and what remains is
  real transfer time; a large `idle` means bands are fed late, and the lever is
  the pump period or a third bounce slot (the verdict on the third slot was
  "closed the gap, bought no fps", and it retired the core-1 feeder unbuilt;
  #66's ledger carries it, so read that before repeating it). A `pump=` near
  the whole transfer would mean the no-acquire patch is not in the image.
* **fps**, against the per-cart ledger, `docs/perf/ledger.md`.

If the serial dev channel is alive on this board (see the RX section — that is
its own open question), the cheapest check needs no diag tick and no hitch:

```
echo 'py ws.comp.bounce_stats()' > /dev/ttyACM0        # (pump, idle, gaps, feed, bands)
echo "py __import__('moy_lcd').pump_stats()" > /dev/ttyACM0
```

The second is the raw C tuple, `(pump, idle, gaps, feed, bands, blocked,
timeouts, errs)`. **`blocked` is the one that answers the whole question**: it
is the µs the CPU actually spent inside `kick`+`drain` for the last frame, i.e.
the same quantity as `flush=`, straight from the driver. `timeouts` and `errs`
must both be 0 — `errs` exists because a `tx_color` failure inside a `drain`
cannot be raised (a drain must not throw into the frame loop), so the counter is
the only place it would ever be visible.

And two things that would say the overlap is *wrong* rather than slow: **tearing
or a band-shaped seam** (the ping-pong or a slot being refilled under a live DMA
— set `async_flush=False` and reflash to confirm the attribution), and **a
hang inside an SD session** (`SD > op` as the last serial line, with PERF DIAG
on: the trace is its), which would mean
a flush outlived a `sync()`. `moy_lcd.pump_stats()[6]` counts flush timeouts;
it should stay 0.

### Stage 8 — the async layer copy

`layer_copy_async=True` on the system canvas in `modules/moy_runtime.py`
ships: `DeviceCanvas` predicts a
screen-wide layer restore from the previous frame and kicks it on the GDMA in
`sync_back`, so `blit_window_from` only waits out the tail. That module carries
the arming rule, why it is safe on this board and the one-flag revert; the
`DRAW2` line is its meter, and the two flags are independent on purpose
(`async_flush` moves the panel transfer, `layer_copy_async` the layer restore),
so flipping one at a time attributes any glass symptom.

```
DRAW2 layer=N.NNms batch=N.NNms map=N.NNms text=N.NNms fill=N.NNms gated(fill=N text=N)
```

Two readings say it has gone wrong rather than flat. **The layer restore's
trips** (`moy_gfx.layer_meter(canvas._lrs)[1]`) count the bounded spin in
`moy_gfx_copy_wait` giving up before the GDMA said done; pixels stay correct
(the sync copy rewrites the same bytes), so a climbing count is the copy
finishing later than the cart's
`_update`, i.e. the overlap paid for and not collected. **`PUMP idle=`/`gaps=`
rising on a layer cart** is the other: the GDMA copy is a full-throttle
PSRAM↔PSRAM blit in the same window as the pump's band memcpys, so if `idle`
rises by more than `layer=` fell the lever is a wash; read the two together or
the reading is meaningless. A stale or torn backdrop is the one failure here
that is a correctness bug rather than a speed one: `layer_copy_async=False`
and reflash.

The image names the browser bundle it was built with, and the build writes
that bundle's pack beside it (`dist/`) for the add-on cart. Build on a tree
with no `firmware/web_runner/dist` and the image names none, with a warning —
such an image serves no console. The warning becomes a hard failure under `CI`
(or `MOYBYTE_REQUIRE_WEB_BUNDLE=1`), because a published image with no
console is a release with no add-on to publish.
