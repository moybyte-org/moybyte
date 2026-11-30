# #118 — Terminal: device system monitor (`top`) — watch usage while a cart runs

- **State:** CLOSED
- **Labels:** build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-11
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/118

## Description

Sub-issue of #114. **Depends on the terminal app foundation #115.**

## Scope (portable device TUI — the "top" of the ssh/vim/top trio)

A `top`/`htop`-style live system-usage view for the **device** (the real `top` binary comes free on the host via tier-2 #116; this is the on-device answer). The headline feature: **watch system usage while a cart runs**.

- Surface what MicroPython/ESP32 exposes: free/used heap (`gc.mem_free()` / `gc.mem_alloc()`), PSRAM, flash/VFS free (`os.statvfs`), CPU/temp where available (`esp32`, `machine`), frame/loop timing from the console's perf capture, and — if reachable — FreeRTOS task stats (native `uctypes`/module; R&D).
- Live-refreshing TUI over the terminal cell grid; runnable **alongside a playing cart** so you can watch the frame-budget/memory pressure the perf ledger (#66) tracks.
- Pure-Python + the `esp32`/`machine`/`gc` modules → portable-tier; degrades gracefully where a stat isn't available.

## Synergy
This is a natural on-device face for the #66 performance ledger — the same numbers, live on-glass instead of over serial.

## Prior art to evaluate
Existing MicroPython memory/task introspection helpers — see the epic #114 research comment.

## Done when
- `top` shows live heap/PSRAM/VFS/timing that updates while a cart plays, on the P4.

## Comments (1)

### nikola-j — 2026-11-11

Landed: `top` (3253830bb), with live process, CPU and memory rows on every board, while a cart runs too.
