# #252 — A virtual board in the browser console: pins, wires and parts

- **State:** OPEN
- **Labels:** maturity:idea, area:hardware
- **Author:** nikola-j
- **Created:** 2026-11-05
- **Updated:** 2026-11-05
- **URL:** https://github.com/moybyte-org/moybyte/issues/252

## Description

Logged 2026-11-05 (owner): not in the OS phases; to do at some point, after a design pass with mockups.

A virtual Moybyte in the web console: a drawn header with the pins from a board.toml's `lease` rows, and a parts tray (LED, button, potentiometer, buzzer, servo, perhaps a small display or sensor). Wires are dragged from pin to part, and an app's `moybyte.lease("gpio5")` drives them exactly as on a real board.

What exists:
- the C lease table (`native/moy_kernel/moy_lease.c`) with a host stand-in for the pins (`runtime/host/lease_sim.py`);
- the LoRa network stand-in (`runtime/host/lora_sim.py`), which could link two tabs;
- the browser build already compiles the native modules.

New:
- the page's board and parts UI, feeding the stand-in;
- a browser `machine` (Pin, UART, SPI) over it.

Fidelity: digital pins, edges, slow PWM (LED fades, servos) and text-speed UART are faithful. Timing-exact protocols (bit-banged, real SPI peripherals) are simplified models.
