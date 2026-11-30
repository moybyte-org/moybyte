# #33 — Perf: tune display SPI clock (try 80 MHz) to raise the full-frame flush ceiling

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-27
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/33

## Description

## Problem

The desktop loop flushes the **whole** 320×240×16-bit framebuffer (≈153 KB) over SPI every frame. That single DMA transfer is the hard ceiling for full-screen carts: measured at ~22 FPS regardless of how little the game draws (carts that draw a lot are bounded earlier by draw cost — see the native-tilemap issue).

The display SPI is currently clocked at **40 MHz** (`firmware/lilygo_t_deck_plus_micropython/modules/tdeck_display.py:30`, `freq = 40000000`). The ST7789 on the ESP32-S3 is commonly driven at 80 MHz, which would roughly **halve** the per-frame transfer time and lift the flush ceiling toward ~35-40 FPS — helping *every* cart, with no cart changes.

## Proposal / experiment

1. Bump `freq` 40 → **80 MHz**, rebuild, flash, and eyeball a full-screen cart (the on-screen FPS counter shows the gain immediately; serial is dead under the native takeover).
2. **Risk — unverified:** higher SPI may tear/glitch rows or be unstable on this panel/wiring. If 80 looks dirty, fall back to **60 MHz**; keep whatever is visually clean. (We're not sure 80 works — that's the point of the experiment.)

## Other levers on the same ceiling (follow-ups, not this issue)

- **Dirty-rect flush** — the compositor already has `flush_dirty()` + a `DirtyTracker`; carts currently bypass it (full `flush()` every frame). Only helps carts that don't `cls()` the whole screen each frame, so limited for arcade games.
- **Lower color depth** — an 8-bit/indexed flush path would halve the bytes on the wire, but needs a palette-expand step at flush time.

Context: surfaced while fixing on-device rendering perf (native `kc_gfx` draw path + FPS counter). The SPI clock is the cheapest single lever; the tilemap primitive (separate issue) addresses the draw-bound side.

## Comments (4)

### nikola-j — 2026-06-26

**Now the active lever.** On-device measurement: the full-frame flush is **bandwidth-bound** — 24-row vs 48-row bands moved Battle City only 11→12 fps (same total bytes). At 40 MHz the 153 KB flush is ~31 ms (~40% of an 83 ms / 12 fps frame; the other ~60% is the cart draw). Bumped the display SPI clock **40→80 MHz** (commit pending build); the FPS delta will confirm the flush fraction. Revert path: 62.5 → 40 MHz if the panel corrupts.

### nikola-j — 2026-06-26

✅ **Verified on hardware.** Display SPI at 80 MHz — no tearing/corruption on the panel, FPS up (Battle City 14–15, Hop ~12). The flush is bandwidth-bound as predicted; this is the flush lever, done. Closing.

### nikola-j — 2026-06-27

⚠️ **Correction to my earlier "80 MHz verified" close.** Device diagnostics + two independent investigations show the 80 MHz config **does not actually deliver 80 MHz on this board** — the flush is a constant ~28ms (153,600 B), which is ~40 MHz effective.

**Root cause (hardware, not config):** the S3's IOMUX-native SPI2 pins are CLK=12/MOSI=11/MISO=13, but the T-Deck wires the panel to SCK=40/MOSI=41/MISO=38 → every line routes through the GPIO matrix, which caps write-only LCD output at **~40 MHz**. Worse, GPIO 11/12 are used for DC/panel-CS on this board, so it can *never* be moved to the IOMUX path. `freq=80000000` is silently clamped to ~40 MHz. Our flush already uses every clean-DMA technique (single CASET/RASET + RAMWRC, hardware byte-swap, PSRAM DMA buffer, max transfer), so there's nothing in our code to fix.

**So 28ms is the hardware flush floor on this wiring.** The real flush levers are **DMA double-buffering** (hide the 28ms under render → frame = max(render, flush)) and **lower internal resolution** (160×120 → ~7-8ms). A genuine ~15ms/80 MHz flush needs a board that wires the panel to GPIO 11/12/13 — i.e. the P4 (#12). Full analysis: `docs/spi_flush_80mhz.md`. The `FLUSHBRK copy=…/tx=…` instrumentation (next build) confirms it empirically. Leaving closed (no action possible — hardware limit), correcting the record.

### nikola-j — 2026-06-27

🔁 **Correcting my previous correction — the FLUSHBRK device data overturns the "40 MHz hardware floor" conclusion.** Measured breakdown of the ~28 ms flush:

```
copy=10.5ms  tx=17.4ms  setup=0  total=27.9ms
```

- **tx = 17.4 ms** is the actual SPI transfer: 153,600 B in 17.4 ms ≈ **~70–80 MHz**. So the panel SPI IS effectively running near 80 MHz — the earlier "matrix caps it at 40 MHz → 28 ms floor → need P4" was **wrong**, because it counted the whole 28 ms as transfer. The clock is fine.
- **copy = 10.5 ms** is the per-frame `_frame[:]=_fb` PSRAM→PSRAM copy — **38% of the flush is removable overhead**, exactly what DMA double-buffering deletes.

**Implications:** flush is not the hardware wall. DMA double-buffer drops the 10.5 ms copy AND hides the 17.4 ms tx → the flush ceiling at 320×240 is ~57 fps (→ ~60 trimming the 5-band overhead toward the 15.4 ms ideal). **So 60 fps at full 320×240 is back on the table** — no P4 required for the flush; the remaining wall is the ~50 ms draw. This is why we instrumented instead of theorizing. (#43/#44 updated.)
