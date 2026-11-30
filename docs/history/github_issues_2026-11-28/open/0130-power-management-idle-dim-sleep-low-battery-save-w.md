# #130 — Power management: idle dim/sleep, low-battery save + warn (T-Deck)

- **State:** OPEN
- **Labels:** maturity:idea, area:tdeck, build:device
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/130

## Description

The T-Deck is battery-powered. The idle ladder dims, runs the saver and blanks the screen, and the bar shows a low-battery glyph. A dead battery mid-play can still lose up to `PMEM_FLUSH_MS` (60 s, `runtime/run/player.py`) of save progress plus the typing-idle autosave window, and nothing sleeps.

**Landed:** the idle ladder's dim, saver and screen-off rungs (e916fd875, c24abcf1d), the T-Deck's battery read (ff9b2d4d7) and the bar's low-battery glyph (`LOW_BATTERY` in `runtime/shell/bar_layer.py`).

**What's left:**
- [ ] **Low-battery warning with a forced flush.** On crossing a threshold, toast a warning and force the pmem flush and journal commit immediately, so a dead battery is an inconvenience instead of data loss. The level is `ws.battery_level()`; the glyph already reads it.
- [ ] **Light sleep.** `native/moy_kernel/moy_idle.h`'s SLEEP rung is a hook only. Display off plus light sleep after a longer idle, woken by the trackball, a key or touch. Care with the I2C poller thread and the WiFi and web-view stack: a connected web viewer should count as not idle.

Non-goals: no deep-sleep instant-on resume of a running cart (exit then sleep is fine); no P4 work for the sleep rung (mains-powered desk board).

Relates to #66 (the deferred pmem flush), #69, #98. The Player and Zero form factors will be battery-first too.
