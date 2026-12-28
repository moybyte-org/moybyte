# M5Stack CoreS3 SE with the Faces Bottom3 and a Faces Gamepad3 or Keyboard3 (`cores3`)

The T-Deck's tier (320x240, one canvas, fullscreen) on M5Stack's CoreS3 SE,
the first console board whose keys are a gamepad. The panel is the shared
SPI driver (`native/moy_lcd`, `MOY_LCD_PANEL_ILI9342` with this board's
hooks), the card shares the panel's SPI2 as the T-Deck's does
(`device/bus_store.py`), and the faces and the FT6336U are the kernel's
input drivers. What is this board's own is `board.toml`,
`boards/MOYBYTE_CORES3/`, `modules/` and `native/moy_cores3/` (the AXP2101,
the AW9523, the BM8563 and the LED bar).

Build: `make firmware-build-cores3` (`dist/cores3/`). Flash:
`tools/board.py cores3 flash` or `make firmware-flash-cores3 PORT=...`.

Updates land through the installer in `factory` (#385;
`native/moy_installer/README.md` has how), which powers this board's panel
and card through `native/moy_cores3/moy_cores3_power.c`, the plain-C half
of the OS's own power code.

## The hardware and where each fact comes from

The sources are M5Stack's own libraries (MIT; THIRD_PARTY.md §2.4a):
[M5GFX](https://github.com/m5stack/M5GFX) (the panel, the board's power
operations, the light), [M5Unified](https://github.com/m5stack/M5Unified)
(the power manager, the amplifier, the clock) and
[M5Faces](https://github.com/m5stack/M5Faces) (the Faces and their bar).

| part | wiring | source |
|---|---|---|
| ESP32-S3 (QFN56), 16 MB flash, 8 MB quad PSRAM | GPIO 26–32 flash/PSRAM, 19/20 USB | the chip's report; `sdkconfig.board` |
| ILI9342C panel, 320x240 | SPI2: SCK 36, MOSI 37, MISO 35 is also D/C, CS 3; 40 MHz (80 MHz was tried and the panel showed black, so 40 MHz stays: owner, 2026-11-27); MADCTL 0x08 (BGR), inverted | M5GFX `Panel_ILI9342`, board detection |
| panel reset, touch reset | AW9523 P1 bit 1 and P0 bit 0, pulsed low 10 ms at bring-up | M5GFX `pmic_ops` |
| backlight | AXP2101 DLDO1: reg 0x90 bit 7 on, reg 0x99 the voltage, codes 20..28 | M5GFX `Light_M5StackCoreS3` |
| microSD | SPI2, CS 4; its MISO is the panel's D/C pad, turned to the card's input for a card session (`native/moy_lcd`, M5GFX's `Panel_M5StackCoreS3::cs_control`) | M5Unified, M5GFX |
| internal I2C | SDA 12, SCL 11, 400 kHz: AXP2101 0x34, AW9523 0x58, FT6336U 0x38, AW88298 0x36, ES7210 0x40, BM8563 0x51, the face 0x08 | M5Unified, M5Faces |
| touch | FT6336U at 0x38, read every pass (its INT reaches GPIO 21 only through the AW9523) | M5Unified |
| touch controls | outlines over the game, which fills the glass (`pad_top`, `runtime/shell/touch_pad.py`'s ON TOP), while touch plays and no pad has been pressed | Settings' Touch controls turns them off |
| speaker | AW88298 over I2S: BCK 34, WS 33, DOUT 13, MCLK 0; AW9523 P0 bit 2 its enable | M5Unified `Speaker_Class` |
| microphone | ES7210 over the speaker's I2S, DIN 14 | M5Unified `Mic_Class` |
| clock | BM8563 at 0x51, UTC, its VL bit the "lost" flag | M5Unified `RTC8563_Class` |
| Faces Gamepad3 | 0x08; IRQ on G10; keys at reg 0x00, active low (bit 0 up, 1 down, 2 left, 3 right, 4 A, 5 B, 6 Select, 7 Start); model 0x03 at 0xD0 | M5Faces `M5Faces_Gamepad3` |
| Faces Keyboard3 | 0x08; IRQ on G10; model 0x02 at 0xD0; its Direct mode (0xF0 = 1) sends a 10-byte frame of the whole matrix once per change, cleared by its read (`native/moy_input/moy_drivers.h`, THE KEYBOARD3) | [its firmware](https://github.com/m5stack/M5Faces-Keyboard3-Internal-FW) (MIT), M5Faces `M5Faces_Keyboard3` |
| Faces Bottom3 LED bar | ten SK6812, five a side; the base's LED IO switch puts their data on M-Bus pin 8 (G5) or pin 23 (G13, the speaker's I2S data) | the Bottom3's schematic (A168), the CoreS3's M-Bus map |

The power-on sequence (`moy_lcd_board_up`, before the panel's bus): the
AXP2101's ADC and DCDC settings (0x23, 0x27, 0x69, 0x10, 0x30, the 4.2 V
charge voltage, the TS pin off), its ALDO rails (0x92 1.8 V, 0x93..0x95 3.3 V)
with DLDO1 off; the AW9523's outputs (P0 0x07, with BUS_OUT_EN 0x02: the M-Bus's 5 V, the LED bar's supply, and USB_OTG_EN 0x20 cleared (USB host, below); P1 0x03 with the boost's bit
0x80), directions (0x04 0x18, 0x05 0x0C), P0 push-pull (0x11 0x10) and every
pin a GPIO (0x12/0x13 0xFF); then the panel's reset pulse and 120 ms. Each
value is M5Unified's `Power_Class::begin` for the CoreS3 and M5GFX's
`pmic_ops`. The AW88298's (`native/moy_audio/moy_codec_aw88298.c`) is
M5Unified's: 0x61 0x0673, 0x04 0x4040, 0x05 0x0008, 0x06 0x14C0 with the
rate's code, 0x0C 0x0064. Its PLL locks on BCK, and the I2S driver's fractional
MCLK divider jitters BCK enough that the lock never holds (SYSST 0x01 shows
PLLS clear, no sound), so the board's profile takes `mclk_whole`
(board.toml `[profile.speaker]`, `native/moy_audio/moy_aud_out.c`): a whole divider, 160 MHz / 28, and the
output and the mix at the rates it gives (2026-11-27). `moy_cores3.reg(0x36,
0x01, 2)` reads SYSST; 0x0311 is locked.

## Input

The driver asks the face for its model at the boot and takes either one
(`native/moy_input/moy_face.c`). Switch the console off to change the face:
it stands on the bus of the power chip, the touch and the speaker, and a
change under power has not been measured. With no face at the boot the driver
looks for one every couple of seconds.

### The Gamepad3

| on the pad | the console's button | |
|---|---|---|
| d-pad | up down left right | |
| A, B | `a`, `b` | confirm, back |
| Start | `start` | the console's key: a tap the system menu or the pause card, held the task manager |
| Select | `select` | and the shift: |
| Select + A, Select + B | `x`, `y` | A's is the menu of what has focus, B's the more menu (`X` and `Y` on a full gamepad) |
| Select + left/right | the shoulders `l` / `r` | the tabs (the router's tab keys, in a text field too); in a game the directions stay |
| Select + Start | | the Editor's Play |

The hints draw these chords (`MOY_UI_PAD_TABS`, `MOY_UI_PAD_MORE`,
`MOY_UI_PAD_OPTIONS` in `boards/MOYBYTE_CORES3/mpconfigboard.h`), and under the
pad the focused row or card draws Select+A's twin, a menu button a tap opens
the same menu with (`MOY_UI_MENU_TWIN`). Touch works beside the pad, and a
paired BLE keyboard is a desk keyboard.

### The Keyboard3

Its 35 keys stand where the T-Deck's do, so it is the T-Deck's keyboard to the
console (`native/moy_input/moy_kbd.c`: the same letters, game keys and Sym
layer), and there is no on-screen keyboard while it is on.

| on the keyboard | the console's button | |
|---|---|---|
| W A S D | up left down right | also where letters do not type: the home, a list, a menu |
| FN + K, N, M, $ | up left down right | the arrows printed on them, in text too |
| L or Space, K | `a`, `b` | |
| O, I, Q, E, $ | `x`, `y`, `l`, `r`, `select` | in a game |
| Enter | `run` | a game's Start |
| ALT | `start` | the console's key, the T-Deck's Mic: a tap the system menu or the pause card, held the task manager; with Backspace back inside text, with Q or E the screens, with Z, Y, X, C, V or A in text that letter's Ctrl |
| Del | | back where nothing is typed |

aA is Shift, SYM and FN its symbol layers, all three held with the key (the
face's own firmware makes them sticky, which Direct mode leaves out). FN also
has Tab (Z), Home (X), End (C), PgUp (V) and PgDn (B); SYM + 0 is Esc, and SYM
tapped alone asks for completion. A key keeps the layer it went down in until
it is let go. The hints name these keys (`MOY_UI_KBD_START` and its neighbours
in `mpconfigboard.h`); the Handbook built for this board names the gamepad's.

The card is the store's when its volume mounts: FAT or exFAT, on an MBR
partition table or none. A card the console cannot read (no filesystem, an
unknown one, or a GPT partition table) leaves the console on its internal
store, and the console asks once the desktop is up whether to format it
(`runtime/system/card_format.py`).

## Power

The AXP2101's power key is the board's switch, in hardware: a press powers
on, a hold of about 4 s powers off. Sleep is the shared idle ladder's (the
system menu's Sleep and Settings' screen-off rung). The status bar's battery
reads the AXP2101's gauge (`battery.PmicBattery` over `moy_cores3.pmic`): the
SE carries no cell of its own, so without a battery base the bar shows none.
On USB with no cell the charger holds BAT at 4.1 V and the gauge reads a full
cell charging, but the charger stopped (reg 0x01's status 101): that reading
is no cell too. With a cell, the control center's first line is its level.

## USB host

What Settings' USB gamepad does to the dev channel is the T-Deck's
(`firmware/lilygo_t_deck_plus_mainline/README.md`, USB host); the reset
button held reaches the ROM loader either way. What differs is the port's
power.

**The port can power a device from the battery.** M5Stack's schematic
(`Sch_M5_CoreS3_SE_v1.0.pdf`, linked from docs.m5stack.com's CoreS3 SE page,
whose spec lists "USB OTG"), page 6: the SY7088 boost (BOOST_EN, AW9523 P1 7)
feeds BUS_OUT through U14 (BUS_OUT_EN, P0 1); USB_OTG_EN (AW9523 P0 5) turns
U17, an ME1502 current-limited switch, on from BUS_OUT to the connector's
VUSB, and turns U18 off, which is what connects VUSB to the AXP2101's VBUS
input. M5Unified's `setUsbOutput` for the CoreS3 and CoreS3 SE is the same
bit, with BOOST_EN on (`Power_Class.inl`). So with USB_OTG_EN on the board
runs from its battery and the port carries the boost's 5 V; it does not
charge, and on no battery it would cut its own supply.

`moy_board_usb_vbus` (`native/moy_cores3`) drives it only while the AXP2101
reads no VBUS (reg 0x00 bit 5): a computer, a charger or a powered adapter
on the port already powers the device, and the boost would push against it.
It asks again each second while the mode is on (the charger pulled, the pad
plugged in), lets it go when the mode goes off, and the bring-up clears it
at every start, since the expander keeps its outputs through a reset.
`moy_usb.vbus()` answers whether the board drives it. The SE carries no
cell, so this needs a battery base.

## LED bar

The Faces Bottom3's LED IO switch belongs in the G5 position (M-Bus pin 8).
In the other, G13, the bar's data line is the speaker's I2S data: every sound
is a frame of garbage to the bar, which lights it up to full white and
warm. The bar keeps the last frame it was sent, so it is written dark by
`boot.py` (G5) and by the panel's bring-up on both pins before the speaker
takes G13 (`moy_lcd_board_up`). The console has no status light: the bar is
an app's, through the `leds` device API (`native/moy_leds/moy_leds.h`,
`moybyte.leds`), shown on G5 by `moy_board_leds_show`, and dark again when
its holder ends.

## On glass

Its checks on glass are the suite's (`tests/glass`, chosen by
`tools/board_caps.py cores3`) and its own hardware's
(`tests/glass/boards/test_cores3.py`: the AXP2101, the clock chip, the
amplifier, the LED bar); `tools/board.py pass cores3` runs them, its perf
checks with them. The USB is the SoC's USB-Serial/JTAG, so the
suite attaches (`[serial] attach_only`) and the flash enters the ROM loader
over USB on its own (`[flash] before = "usb_reset"`).

Download mode by hand: hold the reset button (the small one beside the USB
port) for about 3 s until the green LED lights, then flash.
