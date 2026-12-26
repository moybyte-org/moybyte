# Elecrow CrowPanel Advance 10.1" ESP32-P4 HMI (`elecrow_p4`)

The third ESP32-P4 board: the Waveshare 7B's tier (`firmware/esp32_p4_wifi6_touch_lcd_7b/`)
on a 16 MB flash and this PCB's pins. Same 1024x600 EK79007 MIPI-DSI glass
controller, same GT911, same C6 over SDIO, same CH34x UART console, so the
shared P4 tier (`native/p4/`, `device/p4_desktop.py`, the kernel's DSI
compositors, landscape and upright) runs unchanged. What is this board's is `board.toml`,
`boards/MOYBYTE_ELECROW_P4/` and `modules/`.

Build: `make firmware-build-elecrow-p4` (`dist/elecrow_p4/`). Flash:
`tools/board.py elecrow_p4 flash` or `make firmware-flash-elecrow-p4 PORT=...`.

## On glass

`tools/board.py pass elecrow_p4` builds, flashes and runs the on-glass
suite (`tests/glass`), its perf checks with it; the floors it holds this board
to are `tests/glass/floors/elecrow_p4.py`. The CH340K bridge
survives a reset, so the suite resets the board at open (its `[serial]` block
declares no `attach_only`) and leaves it freshly booted on the desk.

What this board's store changes. The internal store is the tail of the 16 MB
flash after the installer, the one 8.5 MiB app slot, the coredump and pmem
partitions (5.875 MiB from 0xA20000, the code area what LittleFS leaves free
at its end):

- the suite gives the store back before a test when little of it is free, and
  scopes its compiled-cart fixtures to the test (`on_glass.store_room`); it
  carries no doom-sized upload;
- with Works offline chosen, when the browser console add-on (the pack in
  `dist/elecrow_p4/`) does not
  fit the free store beside the room a console keeps for its owner's carts
  (`web_addon.CONSOLE_RESERVE`), a board with no card in use runs without it:
  an update checks the room before it writes anything, records that the
  add-on does not fit (`system/addon_room`) and installs its image alone, and
  the browser console's screen says how much room the add-on needs. A card in
  the slot moves the store onto it, and Get Carts installs the add-on there.
  `pkg` and clock-sync checks in the suite skip while the board's release
  names no cart shelf;
- the idle-SRAM baseline in that guard is this board's own, measured on a
  fresh boot with no radio up (the guard compares only a desk that has had no
  WiFi).

## The board

Elecrow's own name is "CrowPanel Advanced 10.1inch ESP32-P4 HMI AI Display
1024x600 IPS Touch Screen" (SKU DHE04310D). The one on the bench enumerates as
a CH34x USB-UART, `1a86:7522`, answers as an ESP32-P4 (revision v1.3, 40 MHz crystal) and has a 16 MB flash (manufacturer `ba`,
device `4018`). Its factory flash was read back in full before anything was
written (`~/moybyte-backups/elecrow_p4_factory_20261120.bin`, 16,777,216 bytes,
verified against the flash): a table of `nvs`, `phy_init` and one 15 MB
`factory` app at 0x10000, IDF v5.5.2, the vendor's Brookesia demo. Restore it
with `esptool write_flash 0 <that file>`.

The PCB revision of the bench unit (V1.0, V1.1 or V1.2) is NOT confirmed;
this port's pins are the V1.2 schematic's. The revisions differ in the C6's
SDIO data-line order (below) and in the LoRa socket's control pins.

Sources, in order of authority: the vendor repository's Eagle schematic and
its V1.2 hardware guide, the vendor's examples, the wiki, issue threads.

- Repository: https://github.com/Elecrow-RD/CrowPanel-Advanced-10.1inch-ESP32-P4-HMI-AI-Display-1024x600-IPS-Touch-Screen
  (`Eagle_SCH&PCB/1.2/ESP32-P4 Display 10.1 inch V1.2.sch`, its `readme.md`
  hardware guide, the root `readme.md` pin lists, `factory_firmware/`)
- Wiki: https://www.elecrow.com/wiki/CrowPanel_Advanced_10.1inch_ESP32-P4_HMI_AI_Display_1024x600_IPS.html
- The C6 and SDIO wiring: https://github.com/Elecrow-RD/CrowPanel-Advanced-10.1inch-ESP32-P4-HMI-AI-Display-1024x600-IPS-Touch-Screen/issues/10
  (V1.2: factory C6 on ESP-Hosted 2.12.3, EN on GPIO32 with no inverter)
- C6 upgrade traps, a sibling board: https://github.com/lboshuizen/crowpanel-p4-c6-sdio-ota

## Pin map (schematic V1.2, nets read from the `.sch`)

| function | GPIO | status |
|---|---|---|
| MIPI-DSI, 2 data lanes + clock | dedicated pads | EK79007; vendor: 900 Mbps/lane, RGB565, 51 MHz pixel clock, horizontal 160/70/160, vertical 23/10/12 |
| panel reset (`LCD_RESET`) | 41 | schematic; the vendor firmware passes no reset GPIO, this port uses it (the 7B's panel is reset the same way) |
| backlight (MT9201 EN/PWM) | 31 | vendor: 30 kHz LEDC, 11 bit, duty rises with brightness: active HIGH |
| backlight supply gate (`LCD_BK_POWER`) | 29 | gate of Q11, marked `AO3401_NC` in the schematic (not fitted); the vendor firmware never drives it, this port does not either (`never` row) |
| touch GT911: SDA / SCL | 45 / 46 | I2C0, 400 kHz, pulled up to LDO4's rail; the codec-side devices sit behind BSS138 level shifters on the same pins |
| touch reset / interrupt | 40 / 42 | wired, pulled up to LDO4's rail, left undriven; address 0x5D or 0x14 by INT's level at reset, the driver probes both |
| I2S out: BCLK / LRCK / DOUT | 22 / 21 / 23 | the vendor examples drive these directly, with no master clock and no codec registers; this port does the same, 44.1 kHz stereo |
| I2S master clock net (`I2S_MCLK`) | 24 | the schematic routes it to the ES8311, the ES7210 and a PDM microphone; not driven by this port |
| amplifier control | 30 | the vendor code drives it LOW to play; the speakers sounded with it driven low and with it driven high, so it does not gate them on this unit |
| PDM microphone: CLK / DATA | 24 / 26 | the vendor firmware's wiring (its recording lesson: I2S0's PDM receiver, 16 kHz, mono, left slot); this port does the same; GPIO20 is the mic's L/R select, left undriven |
| microSD: CLK / CMD / D0 | 43 / 44 / 39 | SDMMC slot 0, 1-bit: D1 to D3 are not routed to the chip |
| UART0 (CH340K) | 37 TX / 38 RX | console and flasher |
| BOOT button (`SPI_BOOT`) | 35 | strap; low = download |
| C6 SDIO: CLK / CMD | 18 / 19 | SDMMC slot 1 |
| C6 SDIO: D0 / D1 / D2 / D3 | 17 / 16 / 15 / 14 | V1.1 and V1.2; V1.0 is 14 / 15 / 16 / 17 |
| C6 EN | 32 | no inverter: EN is driven directly, high = running |
| UART1 (J2, 3.3 V) | 47 TX / 48 RX | GPIO48 doubles as the vendor LED demo's pin |
| UART3 (J10, level-shifted 5 V input) | 34 TX / 33 RX | 34 is a strapping pin |
| J7 header | 2, 3, 4, 5, 25, 49-54 | |
| 32.768 kHz crystal | 0, 1 | |
| camera (FPC1, SC2336): SCCB | 12 / 13 | this unit has no camera: absent, pins leased |
| USB 2.0 Type-C (J16) | the high-speed OTG port's DP / DM (`USB2_D+` / `USB2_D-`) | CC pins pulled down (R96, R101); its `+VBUS2` reaches the board's 5 V through two Schottky diodes (D007 to `VCC5V`, D008 to `VCC5V_IN`), so it takes 5 V and never gives it |

J16 carries the USB host (`moy_usb`, board.toml's `usb_host` row) and the
drive (`moy_usbdisk`) on the one OTG port. A hub on it enumerates
(2026-12-22). Nothing on the board drives
`+VBUS2`, so a device plugged in there gets no 5 V: a pad or keyboard needs a
USB-C OTG adapter with a charging input or a powered hub, as on the T-Deck.

Not fitted, so ABSENT from `board.toml` rather than zero: the camera. (The microphone is fitted; see the PDM row.) The vendor firmware leaves `reset_gpio_num`
and the camera/audio resets at -1; the schematic has the nets.

### LoRa (not attached on the bench unit)

The vendor's LoRa socket is J9 (SPI + power) with J11 (control). Pins, V1.2
(the vendor Lesson14/15 headers and the schematic agree): SCLK 8, MISO 7,
MOSI 6, SX1262 NSS 10, BUSY 9, DIO1/IRQ 27, NRST 28 (an nRF24 module in the
same socket uses IRQ 9, CE 27, CS 28). V1.0 and V1.1 put IRQ and NRST on 53
and 54. GPIO27 and 28 are shared with UART2 on the same header; software must
not run both. The vendor's own parameters are 915 MHz, 22 dBm: a region's rules
apply. The kernel has an SX1262 driver (`native/moy_net/moy_lora.c`, named by a
`lora` class row with `sck`, `miso`, `mosi`, `cs`, `rst`, `busy`, `irq`); the
row waits for the module. GPIOs 6-10 and 28 are in the `gpio` lease row and 27
(a USB pad) in `never`; moving them into a `lora` row is the whole change.

## Free pins

The `gpio` lease row of `[hardware]` holds exactly these pads: GPIO2, GPIO3,
GPIO4, GPIO5, GPIO6, GPIO7, GPIO8, GPIO9, GPIO10, GPIO11, GPIO12, GPIO13,
GPIO20, GPIO28, GPIO33, GPIO47, GPIO48, GPIO49, GPIO50, GPIO51, GPIO52, GPIO53
and GPIO54; nothing else on the pin map is free. A program's `uart1`
(TX GPIO47, RX GPIO48) and `spi2` (SCK GPIO8, MOSI GPIO6, MISO GPIO7) sit on
those pins by default, and the GPIO matrix can route either unit to others in
the row.

## The traps this port carries

- **LDO4 powers the pad domain and the I2C pull-ups.** The vendor sequence
  acquires LDO3 at 2.5 V and LDO4 at 3.3 V first. `native/p4/moy_dsi` does both
  (`MOY_DSI_IO_LDO_MV`), because the panel comes up before anything probes I2C;
  `moy_sd` pokes no LDO register on this board (the Waveshare's does).
- **The C6's data lines are reversed and its EN is on GPIO32.**
  The ESP-Hosted component's defaults are the P4 function board's (GPIO54,
  D0 to D3 on 14 to 17); `boards/MOYBYTE_ELECROW_P4/sdkconfig.board`
  selects "no development board" so the component accepts the board's.
  The component's reset sense for an EN pin is "active HIGH" (it ends with the
  pin high, the C6 running). The first image set it LOW, which holds the C6 in
  reset: every CMD5 timed out (0x107) for the whole retry window. The vendor
  issue thread's advice to use active low is the opposite and is not what the
  component's reset sequence does. The SDIO clock is 20 MHz, the Guition P4's
  setting (unmeasured here).
- **The C6 runs the Waveshare's `c6_slave/` image** (ESP-Hosted with the
  ESP-NOW shim), put on over SDIO by the slave OTA (the C6 section below), so
  Wi-Fi, BLE and the radio link (`moy_net.Link`, ESP-NOW) all ride it.
- **The SD slot is 1-bit.** A 4-bit bring-up would drive GPIO40-42, the touch
  reset, the panel reset and the touch interrupt.
- **Flash is 16 MB.** The partition table is the Guition P4's (the installer
  in factory, one 8.5 MiB app slot, the store in the tail; #385,
  `native/moy_installer/README.md` section 6). The first cable install on it
  formats the internal store. An update over the air is the installer's:
  staged on the card where the card holds the store, else fetched by the
  installer itself through the C6 (`[installer] net = "hosted"`), which is
  how a console with Use SD card off updates.
- **Rev < v3 silicon**: `CONFIG_ESP32P4_SELECTS_REV_LESS_V3` as on the 7B.
- **The panel's scan clock is a guess.** The vendor's 51 MHz is no divisor of
  the 240 MHz PLL; the port runs 60 MHz (65.8 Hz refresh over the vendor's
  1414x645 timing, hsync pulse 70, vsync pulse 10). 48 MHz (52.6 Hz) is the
  divisor below.

## Unconfirmed

Read from documents, not from this unit: the PCB revision; the touch
orientation (the vendor maps with no swap or mirror; the corner calibration,
`moy_runtime.run_touch_calibrate`, has not run); what GPIO30 does (it gates nothing audible); whether the ES8311 and ES7210 are fitted (neither answered on the bus); the
microphone's gain and orientation (its level was read only from the speaker's
tone, about 300 counts peak against about 100 of room noise; nobody has spoken
into it yet);
that the panel is lit and its picture is right (only the framebuffer and the
scan counters have been read back); the USB bridge's DTR/RTS rest state beyond "attaching and `reboot` work with
the Waveshare's"; the BOOT button's pin (35 from the net names); BLE over the
C6; the SDIO link under a sustained download at 20 MHz.

## The TF card (2026-11-23)

A FAT32 card in the slot mounts as the cart store: `card_store.STATUS` reads
`mounted`, `ws.carts_root` is `/sd/moybyte/carts` and its siblings
(`store.ver`, `system`) sit under `/sd/moybyte`, as on the Guition P4. With
the card in, the browser console add-on installed there (the pack is 2.2 MB,
the internal store had 1.2 MB free) and the webhost's page state read READY;
a boot raises no WiFi (`ws.wifi.driver_up` false at the desk). A fresh boot's
internal SRAM there is what the suite's perf start probe holds to the
board's history.

## First flash (2026-11-20)

The factory flash was saved first (above). `build.sh`'s image, flashed at
0x2000 with the board's `[flash]` facts, booted to the desk in 10 to 25
seconds; the kernel's first light was at 223 ms. Read back over the dev
channel: the DPI scan at about 66 refreshes a second with no underruns (the
60 MHz clock over the vendor's blanking), the GT911 answering at 0x5D with a
touch already read, the C6 on ESP-Hosted 2.12.3 (the component this build
bundles is 2.12.12) with a Wi-Fi scan returning networks, and `board.py
elecrow_p4 reboot` returning to the desk. The card slot reported
`card_init failed: 263` (a timeout) with no card in it, and the carts stayed on
the internal store. The ESP-NOW link reported down (`moy_c6.ping()` false)
against the factory slave, which had no shim (the C6 section below).

## The C6's firmware (2026-12-17)

The factory C6 ran ESP-Hosted 2.12.3, Elecrow's stock slave (DIO, 4 MB, two
OTA slots), which takes an OTA. Its image as Elecrow publishes it (their
GitHub's `example/V1.0/Upgrade P4 to C6 firmware`, `host_performs_slave_ota.zip`,
`network_adapter.bin`, sha256 `d700e875...93fe`, 2.12.3, ESP-IDF v5.5.3) is
the rollback, kept outside the tree (`~/moybyte-backups/elecrow_c6/`); the
factory flash itself cannot be read over SDIO. `tools/board.py elecrow_p4 c6
URL` streamed that image first, as a rehearsal (accepted and activated, the C6
back on 2.12.3), then the Waveshare's `c6_slave/` build (ESP-Hosted 2.12.12,
shim v4): `moy_c6.fwversion()` reads 2.12.12, `moy_c6.ping()` True, a ping
over Wi-Fi answered and the radio check passed on glass. A slave that answers
but misbehaves goes back by the same verb with the rollback image; a C6 that
answers nothing takes an image only over its UART test pads (RX P21, TX P25,
BOOT/GPIO9 P36, EN P39, GND P31 in the V1.2 schematic, issue #10 above; under
the panel), since the stock bootloader has no app rollback.

## Audio (2026-11-20)

The first image kept the schematic's ES8311 path (I2C codec, master clock on
GPIO24). The codec never answered: a SoftI2C scan of GPIO45/46 found only the
GT911 at 0x5D and a device at 0x2F (not an ES8311 at 0x18 or 0x19, nor an
ES7210), so the speaker's start returned "the ES8311 does not answer on the
bus", the output state went FAILED, `devices.present("media")` was false and the
Music app showed "No sound on this console". The vendor's own examples play
through plain I2S on GPIO22/21/23 with no master clock, so the speaker row
names those and the board takes the kernel's codec-less path (the one the
Guition S3 uses). With it the output starts, `devices.present("media")` is
true, a console tone and a cart session's tone were played at console volume
2 of 7 and the owner heard them.

The speakers: the V1.2 schematic has one speaker connector per side, J4
(`VOLP`/`VOLN`, left) and J6 (`VORP`/`VORN`, right). Its fitted path is the
ES8311 into U4, an NS4263B analog stereo amplifier; the alternative, not fitted
in the schematic, is two NS4168 I2S amplifiers (U13 for J4, U3 for J6) on the
same I2S lines, one per channel. This unit plays through plain I2S, so it has
the second arrangement or a variant of it: one amplifier per speaker, each
taking one slot. The speaker row names no master clock, and the board runs 44.1
kHz stereo (`[profile.speaker]`'s `rate`, `MOY_AUDIO_STEREO`, the other P4s' setting, the
mix upsampled 2x), where the first codec-less image ran the default 22,050 Hz
mono; `moy_aud_out.c`'s codec-less slot format now follows `MOY_AUDIO_STEREO`.

## Microphone (2026-11-20)

The `mic` device API was absent: the port declared none because the schematic's
ES7210 never answered on I2C. The vendor's recording lesson uses a PDM
microphone on GPIO24 (clock) and GPIO26 (data), I2S0's PDM receiver at 16 kHz
mono on the left slot, which is the schematic's alternative population (U176,
an `LMA3526B381` part, with R132, R134 and R161/R162 fitted instead of the
ES7210 path). The `mic` row names those two pins, and `MOY_MIC_PDM` and
`MOY_MIC_RATE (16000)` in mpconfigboard.h select `moy_mic.c`'s PDM path: the
speaker moves to I2S1 (`[profile.speaker]`'s `i2s = 1`) because only I2S0 has
the PDM receiver. The filter's start is a step of about 12,000 counts, which
the reader drops with the first quarter second. A recording read 16,000
samples a second with no drops; room noise peaked at about 100 to 180 counts
and the speaker's own 440 Hz tone, played at the same time at a low volume,
at about 300 to 340 (the speaker on I2S1 and the microphone on I2S0 run
together). The device at 0x2F on the I2C bus answered with registers that read
like a status block (0x90 0x0c 0x00 0x00 0x76 0x11 ...), not like an audio part:
it is most likely the board's STC8 power controller, which the schematic puts
on that bus; it is unidentified and unused.
