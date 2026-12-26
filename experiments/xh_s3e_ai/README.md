# XH-S3E-AI_V1.0: the first hour

A small ESP32-S3 voice kit: the name is printed on the purple board. 16 MB
flash, 8 MB PSRAM, a 0.96" 128x64 OLED, a microphone, a speaker on a cable, one
LED, two side buttons, `IO0` and `RST`. No Moybyte port yet: this reads it, backs
it up and shows Moy on it.

**Never plug a battery into the two-pin socket.** It is marked V+ and V-, and
one source calls it a battery socket, but the amplifier (the chip marked NS4168)
and its output filter sit beside it: it is the speaker's. The photos show no
other socket and no charger.

## 1. Before you start

- Plug the screen into the header: its GND, VDD, SCK, SDA go to `GND`, `3V3`,
  `IO42/SCL`, `IO41/SDA`, in that order. **Check that order on the screen's own
  print**: some are sold with GND and VDD swapped.
- Plug in the speaker. Then the board's USB-C into the PC, with no other new
  board connected. The boards already in use may stay.
- No free USB port on the PC: `.venv/bin/python tools/board.py ports` shows which
  boards are "held" by running work; unplug one that is not.
- Look at what the factory firmware does first, and take a picture of it.

## 2. The steps

In a terminal, at the top of the repository, one after another. Each says what
it found, and stops by itself when something is not as expected.

```bash
.venv/bin/python experiments/first_light/first_light.py xh_s3e_ai read
.venv/bin/python experiments/first_light/first_light.py xh_s3e_ai backup
experiments/first_light/build.sh xh_s3e_ai
.venv/bin/python experiments/first_light/first_light.py xh_s3e_ai flash
```

`backup` reads the whole flash twice and keeps it only if both reads are the
same. **To put the board back exactly as it came:**

```bash
.venv/bin/python experiments/first_light/first_light.py xh_s3e_ai restore
```

If a step cannot connect: hold `IO0`, press and let go of `RST`, let go of
`IO0`, and run the step again. [What keeps this off the other
boards](../first_light/README.md).

## 3. What you should see

On the screen: Moy, `moybyte`, the chip's revision, `16 MB, 8 MB`. For the text,
leave this running:

```bash
.venv/bin/python experiments/first_light/first_light.py xh_s3e_ai listen
```

It says it all again every few seconds until you press something. Ctrl+C ends
it.

| press | what happens |
|---|---|
| `+` | a quiet quarter-second note |
| `-` | it listens for a second and prints how loud it was: once in silence, once speaking |
| `IO0` | the LED: red, green, blue, off, all dim |

| if | then |
|---|---|
| dark screen, and `i2c:` prints no `0x3c` | the screen's four pins (above) |
| dark screen or a shifted picture, and `0x3c` is there | the larger 1.3" kit has another screen chip, the SH1106 |
| the picture is upside down | that is how the screen is mounted; note it for the port |
| no note | is the speaker in; then GPIO 17 |
| the microphone prints 0, or the same whatever you say | one owner found the same (the issue below); the port has to find the pins |
| `psram: 0 MB` | it is not the N16R8 module: a finding |

## 4. Pins

"Photo" is read off the print on the board; "source" is somebody's code or
report for this very board; "guess" is neither.

| what | GPIO | from |
|---|---|---|
| screen (I2C, address 0x3C) | SDA 41, SCL 42 | photo; the address from a source |
| `IO0` button | 0 | photo |
| `+` and `-` buttons | 40 and 39 | source |
| speaker amplifier (NS4168, I2S) | data 7, bit clock 15, word clock 16 | source, two agree; the chip from the photo |
| amplifier on | 17, high is on | source: one board needs it, another does not |
| microphone (I2S) | word clock 4, bit clock 5, data 6 | source: two say it works, one says it does not |
| LED | 48 | source; that it is a WS2812 is a guess by its look |
| `TXD`, `RXD` on the header | 43 and 44 | guess: the chip's usual pins |
| touch button | 43, or 47 | sources disagree, and the photos show none: likely one you add |
| the flat-cable footprint | not known | nothing found |
| two-pin socket | the speaker's | photo, against a source that says battery |

Sources: xiaozhi-esp32's [pull request 2194][pr] (its author runs it on both
screen kits) and [issue 2206][issue] (another owner's tests, a third's settings,
and photos).

[pr]: https://github.com/78/xiaozhi-esp32/pull/2194
[issue]: https://github.com/78/xiaozhi-esp32/issues/2206
