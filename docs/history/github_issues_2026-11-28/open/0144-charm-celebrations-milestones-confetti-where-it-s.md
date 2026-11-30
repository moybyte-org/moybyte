# #144 — Charm: celebrations & milestones — confetti where it's earned

- **State:** OPEN
- **Labels:** maturity:idea, area:charm, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/144

## Description

# Charm: celebrations & milestones — confetti where it's earned

**Status:** OPEN — idea. Sub-issue of the charm tracker (#140).
**Relates to:** #21 (achievements, shipped — the delivery rail), the #111 journal (milestone DATA already recorded), #129 (OOBE name), #131 (profiles/birthdays), #125 (first publish), blocks→code graduation (already celebrates — the precedent)

## One line

The graduation celebration proved the pattern; extend it to the moments that deserve it: **first cart ever run**, first project created, first publish, a project's 100th commit, "you've made 10 things" — plus the personal ones: **"good morning, Maja"** on boot and confetti on a birthday.

## Shape

- **A milestone registry** in the shell: `ws.milestone("first_run")` — idempotent, persisted beside achievements (one system, achievements ARE milestones with art; avoid a parallel store). Emitters are one-liners at spots that already exist (Player run-ok, store create, journal commit count, publish-ok).
- **The celebration primitive**: one shared full-screen-safe moment — indexed-palette confetti burst + a jingle (sound sub-issue) + one line of text — kid-dismissable instantly, never blocking longer than a tap. Confetti on an indexed canvas is nearly free (a few dozen `pset`s/frame for ~1s).
- **Personal moments**: boot greeting uses the OOBE console name / profile name + daypart ("good evening"); birthday from the profile (optional field, never required) triggers the confetti ONCE that day at first boot. Costs almost nothing; remembered forever.
- **Taste rules**: celebrate CREATION milestones, not engagement streaks — no daily-login mechanics, no FOMO, nothing that rewards time-spent over things-made. Frequency-capped so it stays rare enough to mean something.

## Non-goals

- No streaks/points/gamification economy, no sharing prompts inside celebrations, no notification-style re-engagement.
