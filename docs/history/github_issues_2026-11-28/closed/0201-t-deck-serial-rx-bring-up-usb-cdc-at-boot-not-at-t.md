# #201 — T-Deck serial RX: bring up USB CDC at boot, not at the REPL (upstream micropython#18581)

- **State:** CLOSED
- **Labels:** maturity:spec, area:hardware, area:tooling
- **Author:** nikola-j
- **Created:** 2026-08-16
- **Updated:** 2026-08-17
- **Closed:** 2026-08-17
- **URL:** https://github.com/moybyte-org/moybyte/issues/201

## Description

The T-Deck has no serial test harness — every verification on that board is by eye — because typed input never arrives under the desktop. **Root-caused 2026-08-16, and it is upstream, not our USB stack.**

## What it actually is

MicroPython initialises TinyUSB CDC **only when the REPL is reached** — [micropython/micropython#18581](https://github.com/micropython/micropython/issues/18581), a v1.27.0 regression (v1.26.1 was fine, and v1.28 still has it). Our console boots straight into `run_desktop()` and never returns to the REPL, so CDC is never brought up. The host is left talking to the USB-Serial-JTAG interface, which carries TX and whose input nothing reads.

**The USB product id is the tell, and it is decisive:**

| PID | state | RX |
|---|---|---|
| `303a:1001` | REPL never reached | dead |
| `303a:4001` | TinyUSB CDC up | works |

Both were observed on the same board the same night. The mainline port's **stage-1 panel smoke returns to the REPL**, enumerated `4001`, and answered typed commands. The **full console takes the loop**, stays on `1001`, and a host `write()` times out having transferred **zero bytes** — the OUT endpoint is never drained.

## What this corrects

Two recorded explanations are wrong and are now corrected in CLAUDE.md:

1. *"this fork's USB-CDC stack has no at-arrival interrupt-char scan"* — false. `tud_cdc_rx_cb` does scan and is linked into the shipping image.
2. *"`sys.stdin.readline()` blocks per character"* — a real hazard, but not this: nothing reaches `sys.stdin` to block on.

It also explains why the two in-loop serial experiments were built, glass-tested and reverted: they could not have worked, because the bytes never left the host. And it means **rebuilding on mainline changes nothing by itself** — the mainline port hits the identical wall for the identical reason.

## The fix

Bring CDC up at **boot**, independent of the REPL. Either:

* configure the console as TinyUSB CDC in sdkconfig rather than USB-Serial-JTAG (the shape that fixed the analogous ESP32-C3 reports: `CONFIG_ESP_CONSOLE_USB_CDC=y` with `CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG` off), or
* call the USB device init explicitly before the desktop takes the loop.

Try it on the **mainline port branch** (`tdeck-mainline-full`) first — breaking things there is free, and that build already reaches the REPL in its stage smokes, so the working and broken cases are one flag apart on one image.

## Why it is worth real effort

It hands the T-Deck the P4's entire on-glass harness — `state`, `swipe`, `py`, `run`, `diag`, and `tests/test_p4_on_glass.py`'s 22 checks pointed at a second board. That is worth more than the ~0.5MB of flash the LVGL removal frees, and it is the reason this board has been the one verified by eye all session.

The P4 is unaffected: its CH343 is a separate USB-UART chip, not the S3's native USB.

## How it was found

By writing bytes to the port and watching for backpressure, instead of reasoning about the parser. Seven theories died on this board first; the first measurement taken *below* our own code settled it in one step.

## Comments (2)

### nikola-j — 2026-08-16

**Root cause corrected — this is not micropython#18581. It is one line of our own sdkconfig.**

The board left the ESP-IDF default: **UART0 primary, USB-Serial-JTAG secondary.** A secondary console is *output only*, and Espressif's `esp_system/Kconfig` says so on the choice itself:

> "This secondary output currently only supports non-blocking mode without using REPL. If you want to output in blocking mode with REPL **or input through this secondary port**, please change the primary config to this port."

So TX flowed over USB while **input was read from the primary — UART0**, whose RX is GPIO44 on the expansion header, unconnected and floating. Every observation follows from that and nothing else:

- TX perfect, RX silent
- `SERIAL rx=1 lines=0 partial=1` — one stray byte in 150 s, off a floating pin
- a host `write()` timing out having transferred **zero** bytes, DTR high or low — nothing on the device was reading that endpoint, because by configuration nothing was meant to

**Why the earlier diagnosis was wrong:** TinyUSB is not even linked into the image — `tusb_init` and `tud_cdc_rx_cb` are both absent from the elf — so a CDC-init-at-REPL regression cannot be the cause. It also isn't "no at-arrival interrupt-char scan" (CLAUDE.md's older claim), nor `readline()` blocking per character; there was nothing to block on. And no TinyUSB is required: the S3's USB-Serial-JTAG peripheral is bidirectional on its own once it is the **primary** console.

**This was never a fork-vs-mainline difference.** Both builds left the same default, which is why the shipping fork has no serial harness either — and why the wrong explanation sat in CLAUDE.md for months, steering everyone away from the console routing.

## Fix

Two lines on the mainline board (`f381c86` on `tdeck-mainline-full`):

```
CONFIG_ESP_CONSOLE_UART_DEFAULT=
CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y
```

Confirmed in the generated sdkconfig (`SECONDARY_NONE=y` now follows automatically). Image 3,566,736 B, host suite green. UART REPL stays enabled — it costs nothing and keeps the header pins usable with a USB-UART adapter, which is precisely what the P4 has soldered on and why *that* board's serial has always worked.

## Unverified

Owner is away, board is off. What proves it, in order: the USB product id at the desktop, then `SERIAL rx=`, then a reply.

- `rx=` climbing as you type → it worked
- `rx=` still frozen at 1 → it did not

If it works, `echo state > /dev/ttyACM0` answers with the console's JSON, and `tools/p4_autotest.py`'s approach can be pointed at this board — 22 on-glass checks that today only the P4 can run.

**The shipping fork should get the same two lines** once this is confirmed on glass. That is the larger prize: it would end verification-by-eye on the board that ships.

### nikola-j — 2026-08-17

Closing: everything this issue asked for exists and is verified on glass.

* **RX works** on the mainline port (the comment above corrected the root cause: our own console sdkconfig, not micropython#18581 — three changes only sufficient together, recorded in CLAUDE.md's RX section and the board's `sdkconfig.board`). The fork build, which could not be fixed the same way, was deleted 2026-08-17.
* **The payoff this issue priced** — "the P4's entire on-glass harness pointed at a second board" — landed today: the dev channel is ONE shared class on both boards (`runtime/dev_channel.py`, `f157729`), including `swipe` on the T-Deck, and **`tests/test_tdeck_on_glass.py`** (gated on `MOYBYTE_TDECK_PORT`) passes **8/8 on the owner's T-Deck**.
* Two hardware facts learned while pointing the harness at this board, now written into `tools/p4_autotest.py` and the suite: the T-Deck must be **attached without reset** (its USB-Serial/JTAG is on the SoC — a reset re-enumerates USB under the open handle and reads-forever-empty), and the port must be opened with **DTR/RTS asserted** (pyserial/miniterm default); opening with both deasserted — the P4's correct line state — chip-resets it (`rst:0x15`). For a wedged board, `esptool --before usb_reset` connects where `default_reset` write-times-out.
