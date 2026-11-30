# #145 — Charm: time & seasons — the machine feels inhabited

- **State:** OPEN
- **Labels:** maturity:idea, area:launcher, area:charm, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/145

## Description

# Charm: time & seasons — the machine feels inhabited

**Status:** OPEN — idea. Sub-issue of the charm tracker (#140).
**Relates to:** #130 (idle/attract mode — the same "what does the machine do when you don't" question), #38 (wifi → NTP so the clock is TRUE), the sakura cart (the petals are right there), moy_night wallpaper

## One line

The bar has a clock — let the OS *feel* time: `moy_night` gets a `moy_day` twin and the default wallpaper follows dusk/dawn; sakura petals drift in spring, snow in December; the clock's colon blinks; the WiFi icon pulses gently while connecting.

## Shape

- **Prerequisite: true time.** NTP sync when wifi connects (tiny; the webserver/OTA code is adjacent) + a graceful "time unknown" mode (no seasonal wrongness when the clock is 1970).
- **Day/night wallpaper**: a paired-wallpaper convention (`moy_night` ↔ `moy_day`, swap at computed dusk/dawn or fixed hours v1). The swap is ONE full repaint at a boundary — the idle redraw gate stays intact between.
- **Seasonal touches are wallpaper-layer, opt-out, and CHEAP**: a sparse particle pass (petals April, leaves October, snow December) drawn only while the world repaints anyway (input-driven frames), pinned off on web view / perf-diag mode. Same dirty-rect discipline as the creature (#142).
- **Living bar details**: colon blink (1Hz, a 2-cell dirty rect), wifi-connecting pulse, a battery icon that sips. Each is a few pixels — but they read as a heartbeat.
- **Taste rule**: seasonal ≠ holiday-branded. Petals and snow, not logos and mascatalogs; nothing religious/commercial.

## Non-goals (v1)

- No weather-from-the-internet wallpaper (cute but a #133 consumer later), no per-cart season API, no location awareness (fixed-hour dusk is fine).
