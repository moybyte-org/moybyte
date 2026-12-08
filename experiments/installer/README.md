# The installer spike (#111)

A minimal ESP-IDF app for the `factory` partition of a one-slot console: it
copies a staged, signed image into `ota_0`. It is the spike behind
`docs/future/installer_2026-12.md`, built for the Guition S3 and the Guition
P4 only, and no board image carries it. Its measurements are in #111.

| file | what |
|---|---|
| `main/installer.c` | the installer: the PSRAM hand-off, then the card's `update/new.bin` with `update/new.json`; the manifest judged by `native/moy_net/moy_ota.c`'s pure half under the baked keys; erase, write, read back, `esp_image_verify`, boot |
| `main/stage.h` | the PSRAM hand-off's header |
| `main/stubs.c` | what `moy_ota.c`'s pure half takes from the kernel: its allocator and its hash |
| `partitions_guition_*.csv` | the tables the spike ran on (the proposal in the design doc) |
| `sdkconfig.guition_*` | each board's MSPI and PSRAM profile, as its OS image runs it |
| `build.sh` | `build.sh BOARD [card] [display] [bench] [crash]` into `build/` |
| `main/display.c`, `main/font.h` | the P4's text screen and its 6x11 font |
| `bench.py` | the PSRAM retention bench: fill every physical byte, reset by a chosen kind, check every byte |
| `stage_from_os.py` | the OS's half of the hand-off, run on a console with `tools/board.py BOARD py --file` |
| `stage_card.py` | the OS staging the image it runs on the card, as the installer reads it |

Variants: `card` adds the card source (exFAT included: `build.sh` builds
ESP-IDF's FatFS with it on, as the OS reads cards); `display` adds a text
screen on the Guition P4 (`main/display.c`); `bench` adds a line console on
the USB-Serial/JTAG and waits for it instead of installing at boot; `crash`
aborts at boot, the broken `ota_0` of the boot-ladder test.

The bench's words: `fill SEED [nowb]` and `check SEED` (every physical byte
of PSRAM), `reset KIND` (`sw`, `panic`, `iwdt`, `mwdt`, `rwdt_sys`,
`rwdt_rtc`, `deepsleep`, and `busy_` before a watchdog's kind to fire it
while the CPU streams PSRAM), `scan` and `diff` (the hand-off found, judged,
and compared with `ota_0` byte for byte), `run` (the installer), `cut MS`
(the installer under an RTC watchdog that resets the chip and its RTC domain
MS from now: the power cut's stand-in), `cardfail BYTES` (the card's reads
fail past BYTES during the copy: the card pulled), `boot ota0|factory`,
`settle` and `why` (the reset reason).

The order of operations is the installer's invariant: the next boot points at
`factory` before the slot is erased, and at `ota_0` only after the written
image reads back with the manifest's sha256 and passes `esp_image_verify`.

The bench runs inside the board's session (`tools/board_session.py`):

```bash
experiments/installer/build.sh guition_s3 bench
# bootloader, table, the bench in factory, an OS image in ota_0, otadata erased
experiments/installer/bench.py guition_s3 --kinds sw,panic,iwdt,mwdt,rwdt_sys,rwdt_rtc,cable --rounds 25
```

On the P4 the bootloader reads the table at 0x10000 (the proposal) and an OS
image built for 0x8000 reads a copy of the same table there, so the spike
flashes it at both.
