# A new board's first hour

How a board nobody here has seen before is read, backed up, given its first
image, and put back as it came. Two boards have a page: the camera
([`p4x_eye`](../p4x_eye/README.md)) and the small voice kit
([`xh_s3e_ai`](../xh_s3e_ai/README.md)). `first_light.py` does each step and
prints every esptool command it runs.

## Why a program and not a list of commands

Most boards here flash over the chip's own USB serial, so they all have the
same USB id (`303a:1001`), and `/dev/ttyACM` numbers move at every replug.
esptool with no port tries them all, and resets each it opens. So:

- **The board is found by its USB serial number**, the chip's own MAC, which is
  read without opening a port. A board `tools/board.py` has learned is in use
  here and is never opened. Exactly one other must be plugged in.
- **The port is named by that serial number** from then on, so a replug cannot
  put another board behind it.
- **The chip is asked before every step**: its kind, revision, flash size and
  MAC, and that secure boot and flash encryption are off.
- **Nothing is written without a backup of that very board**, read twice and
  compared, and a backup goes back only onto the board it came from.

## What esptool ensures by itself, and what it does not

An image's header names the chip and the revisions it runs on, and
`write_flash` refuses the wrong one before it erases anything, **only for a file
written at the bootloader's address**. So:

| what is written | onto the wrong board |
|---|---|
| the camera's `first_light.bin` at 0x2000 | refused below v3.1, and on every chip but an ESP32-P4 |
| the same file at another address | written, with a note |
| **a whole-flash backup at 0, on any P4** | **written, nothing is checked**: it starts with filler, not an image |
| an ESP32-S3 image at 0 | refused on another chip; **written onto any ESP32-S3** |

`--force` turns the refusals off, and is never needed here.

## Where things are kept

`~/moybyte-backups/first_light/<board>-<serial number>/`: `factory.bin`, its
checksum beside it, and `efuse.txt`. They hold the maker's firmware and may hold
a saved WiFi password: they stay out of the repository.
