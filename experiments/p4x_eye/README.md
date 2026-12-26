# ESP32-P4X-EYE: the first hour (#473)

Espressif's camera board: an ESP32-P4 of revision v3.1 or later
(`native/p4/v3.md`), 16 MB flash, 32 MB PSRAM, an ESP32-C6 for radio, a 240x240
ST7789 screen, an OV2710 camera, a microphone, three buttons and an encoder
([user guide][guide]). `main/first_light.c` shows Moy on its screen and prints
what the board is; it writes nothing to flash and starts no radio.

[guide]: https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32p4/esp32-p4x-eye/user_guide.html

## 1. Read it, before anything is written

The USB port marked **Debug** (the other is the camera's own USB device). Power
switch on I. PORT is its `/dev/serial/by-id/` path: other boards here have the
same USB ids, so take the one that appears as this board is plugged in.

```bash
E=".venv/bin/python -m esptool --chip esp32p4 -p PORT"
$E chip_id                    # the revision: v3.1 or later, else stop here
$E flash_id                   # 16 MB
$E get_security_info          # secure boot and flash encryption both off
.venv/bin/python -m espefuse --chip esp32p4 -p PORT summary > efuse.txt   # reads only
```

No answer: hold Boot (the gear), press Reset (the arrow), let go of Boot.

Then its whole flash, twice, and the two must be the same file:

```bash
$E -b 921600 read_flash 0 0x1000000 eye_factory_a.bin
$E -b 921600 read_flash 0 0x1000000 eye_factory_b.bin
sha256sum eye_factory_*.bin
```

Keep one with `efuse.txt` outside the repo (it is Espressif's firmware, and may
hold saved WiFi). It goes back with `$E write_flash 0 eye_factory_a.bin`. The
factory camera app is worth a look first: it shows that the screen, camera,
buttons and encoder all work.

## 2. First light

```bash
experiments/p4x_eye/build.sh
$E write_flash 0x2000 dist/p4x_eye/first_light.bin
```

On the screen: Moy, `moybyte`, and the revision, flash and PSRAM. On the Debug
port at each start (press Reset): the same in full, whether the picture was
drawn, the addresses that answer on I2C, then a line for each press and turn.

| if | then |
|---|---|
| esptool refuses the image | the chip is not v3.1 or later: this is a finding |
| the port prints, the screen is dark | GPIO 12 (its power) and 20 (its light), then GPIO 15's reset |
| the colours are a negative | the `invert_color` line |
| the encoder is silent | the `ldo 4` line |
| `psram: 0 MB` | the boot log says why; the rest still runs |

## 3. Pins

From Espressif's [board support code][bsp] and [factory demo][demo], both for
the ESP32-P4-EYE. The P4X-EYE's guide gives the chip's revision as the one
difference between the two boards; step 2 checks the screen's and the buttons'.

| what | GPIO |
|---|---|
| screen (SPI2, mode 0, 80 MHz in the BSP) | data 16, clock 17, CS 18, DC 19, reset 15, light 20 (low is on) |
| power of screen and camera | 12 |
| camera (OV2710, MIPI-CSI) | clock 11 (24 MHz), reset 26, control on I2C |
| I2C (camera, QMA6100 accelerometer) | SDA 14, SCL 13 |
| buttons | 3, 4, 5; encoder press 2; Boot 35 |
| encoder | A 48, B 47, pulled up from LDO 4: without it they read nothing |
| microphone (PDM) | clock 22, data 21 |
| white light | 23 |
| SD card (4 bit) | clock 43, command 44, data 39 to 42, inserted 45, power 46 (on at 0), IO supply LDO 4 |
| battery | ADC2 channel 2, half the voltage |
| the C6's enable | 9 |
| free, on the side header | 6, 7, 8, 10, 34, 37, 38, 50 to 54, with 5 V, ground and the I2C |

There is no speaker and no touch; the header has the pins an I2S amplifier
needs. The C6 is on 4-bit SDIO as on our other P4
boards (its IO 18 to 23, the guide's schematic); which GPIOs of the P4 that is
stands in none of these sources but in the board's [whole schematic][sch], the
first thing WiFi needs.

[bsp]: https://github.com/espressif/esp-bsp/tree/master/bsp/esp32_p4_eye
[demo]: https://github.com/espressif/esp-dev-kits/tree/master/examples/esp32-p4-eye
[sch]: https://documentation.espressif.com/ESP32-P4X-EYE-EN.zip
