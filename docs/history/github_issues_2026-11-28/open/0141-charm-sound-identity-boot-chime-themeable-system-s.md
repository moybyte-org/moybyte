# #141 — Charm: sound identity — boot chime + themeable system sound pack

- **State:** OPEN
- **Labels:** maturity:idea, area:audio, area:charm, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-10-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/141

## Description

# Charm: sound identity — boot chime + themeable system sound pack

**Status:** OPEN — idea. Sub-issue of the charm tracker (#140).
**Relates to:** #97 (audio tracker), #82 (P4 codec — until then this is T-Deck-only), #50/#92 (music editor — the chime should be composable IN our own tracker format, dogfooding), #21 (achievement jingle hook)

## One line

The console is functionally mute outside games. A **signature one-second boot chime** (the PICO-8 "doo-doo-doo" effect — kids will hum it) plus a tiny **system sound pack**: soft blip on tap, whoosh on window open/close, a comedic "bonk" for errors, a fanfare for achievements.

## Shape

- **The chime is brand**: composed in our own music format, played by the existing AudioEngine at desktop-up (after the panel, so it lands with the first frame — boot *feels* faster when it has a downbeat). One canonical chime; theme variants may re-voice it, never re-write it.
- **The pack is an event→sound table** in the Workstation (`ws.sfx("tap"|"open"|"close"|"error"|"achieve"|...)`) — chrome calls name EVENTS, never files, so themes/settings can swap the set. ~6–10 sounds, each <0.3s, synth-voice cheap (no PCM needed — #70 not a dependency).
- **Themeable alongside visual themes**: each theme family may carry a sound set (night = softer/rounder, light = brighter); default set shared. Rides the existing theme token plumbing.
- **A master toggle + volume in Settings** (and OFF is respected everywhere — classroom mode).
- **Perf**: sounds trigger on input edges, not per-frame; the engine tick already runs. Zero new frame cost.

## Non-goals (v1)

- No speech, no long stingers, no per-cart system-sound overrides.

## Comments (1)

### nikola-j — 2026-10-18

Owner, 2026-10-18: sounds on taps across the OS, "so it's a bit like Nintendo". This is part of the planned OS-wide animation and feedback pass, together with #146 (press states, the pick-up lift) and #237 (the busy indicator).
