# ESP32-P4X-EYE: the first hour (#473)

Espressif's camera board: an ESP32-P4 of revision v3.1 or later
(`native/p4/v3.md`), 16 MB flash, 32 MB PSRAM, an ESP32-C6 for radio, a 240x240
ST7789 screen, an OV2710 camera, a microphone, three buttons and an encoder
([user guide][guide]). `main/main.c` shows Moy on its screen and prints
what the board is; it writes nothing to flash and starts no radio.

[guide]: https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32p4/esp32-p4x-eye/user_guide.html

## 1. Before you start

- The board has two USB-C sockets: use the one marked **Debug**. The other is
  the camera's own USB.
- Power switch on **I**. No other new board connected; the boards already in use
  may stay.
- No free USB port on the PC: `.venv/bin/python tools/board.py ports` shows which
  boards are "held" by running work; unplug one that is not.
- Try the factory camera app first: it shows that the screen, the camera, the
  buttons and the knob all work.

## 2. The steps

In a terminal, at the top of the repository, one after another. Each says what
it found, and stops by itself when something is not as expected.

```bash
.venv/bin/python experiments/first_light/first_light.py p4x_eye read
.venv/bin/python experiments/first_light/first_light.py p4x_eye backup
experiments/first_light/build.sh p4x_eye
.venv/bin/python experiments/first_light/first_light.py p4x_eye flash
```

`read` wants a chip of v3.1 or later and 16 MB of flash. `backup` reads the whole
flash twice and keeps it only if both reads are the same. **To put the camera
back exactly as it came:**

```bash
.venv/bin/python experiments/first_light/first_light.py p4x_eye restore
```

If a step cannot connect: hold Boot (the gear), press and let go of Reset (the
arrow), let go of Boot, and run the step again. [What keeps this off the other
boards](../first_light/README.md).

## 3. What you should see

On the screen: Moy, `moybyte`, and the revision, flash and PSRAM. The same in
full, whether the picture was drawn, the addresses that answer on I2C, and a
line for each press and turn, are printed; leave this running:

```bash
.venv/bin/python experiments/first_light/first_light.py p4x_eye listen
```

It says it all again every few seconds until you press something. Ctrl+C ends
it.

| if | then |
|---|---|
| `read` stops at the chip's revision | it is not v3.1 or later: a finding; write nothing |
| the port prints, the screen is dark | GPIO 12 (its power) and 20 (its light), then GPIO 15's reset |
| the colours are a negative | the `invert_color` line |
| the encoder is silent | the `ldo 4` line |
| `psram: 0 MB` | the boot log says why; the rest still runs |

## 4. Pins

From Espressif's [board support code][bsp] and [factory demo][demo], both for
the ESP32-P4-EYE. The P4X-EYE's guide gives the chip's revision as the one
difference between the two boards; the first image checks the screen's and the buttons'.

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
