# #49 — Audio: feed I2S from a dedicated core-1 task (decouple from render loop)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-27
- **Updated:** 2026-06-27
- **Closed:** 2026-06-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/49

## Description

## Audio: feed I2S from a dedicated core-1 task (decouple from the render loop)

The remaining audio crackle (after the native mixer + bigger ring) is because the I2S feed runs in the render loop: `DeviceAudio.tick()` fires once per ~50–60 ms frame on core 0 (the MicroPython VM core), so the DMA ring drains/under-runs during long draws. Bigger buffers only mask it.

**Fix:** a native C FreeRTOS task pinned to **core 1** owns the I2S write loop, mixing the current voice state continuously and independently of core 0's frame time (the model PixelRoot and most MCU games use; research doc §5.3 Rank 6). MicroPython can't run on core 1, but a pure-C task can. I2S is on its own pins (BCK=7/WS=5/DOUT=6), separate from the SPI display/SD bus, so there's **no #40 shared-bus interaction**. `DeviceAudio` becomes a thin control surface (sfx/beep/music → shared voice state); the single-core `tick()` feed stays as a revert-able fallback.

Agent dispatched. Relates to #16 (audio).

## Comments (1)

### nikola-j — 2026-06-27

✅ Done + on device. Core-1 I2S feeder task (pinned to core 1, decoupled from the render loop) is the default and fixed (rapid-sfx commit via the gen counter); the single-core path is the revert-able, now-hardened fallback. Owner: sound is fine. Closing.
