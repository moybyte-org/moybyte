# #140 — [tracker] Charm & personality — the OS as something kids love

- **State:** OPEN
- **Labels:** tracker, maturity:idea, area:charm
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-10-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/140

## Description

# Charm & personality — the OS as something kids love

**Status:** OPEN; a tracker (living issue). Charm is a SYSTEM, not decoration: the consoles kids stay loyal to (PICO-8, Playdate, Wii, Tamagotchi) treat personality as an engineering discipline. This track makes it one for Moybyte.

## Mission

The difference between "an educational device" and "a machine kids love" is a hundred small moments: what boot sounds like, what a crash says, whether the machine knows your name and your birthday, whether there's a creature living in it. Each sub-issue below is one theme; this tracker holds the ranking, the principles, and the state.

## Principles (apply to every sub-issue)

- **Charm never costs frames.** Everything here lives inside the #66 frame-budget discipline and respects the idle redraw gate (an idle desktop stays free; sleeping pets are cheap pets). If a delight lever fights a perf lever, perf wins and the charm gets redesigned cheaper.
- **Charm is themeable.** Wherever a theme token exists, a charm asset rides it (sound sets per theme family, mascot palette per theme).
- **Warmth over cuteness in text.** The machine is a friendly workshop companion, not a cartoon that talks down to kids. The working contract is `docs/os_voice_v1.md` (#147).
- **Secrets are load-bearing.** Some charm must be undocumented (the hidden-depth sub-issue); discovery is the feature.

## Ranked by charm-per-effort (current read)

1. Sound identity (boot chime + system sound pack): identity in one second.
2. ~~The voice: shell-text style guide + audit~~. SHIPPED: `docs/os_voice_v1.md` and the string audit across the shell (#147, closed). The string table it pairs with is #135.
3. The resident creature: the biggest emotional payoff, for medium effort.
4. Friendly failure: meets kids at their most frustrated moment.
5. Celebrations & milestones: the data already exists (journal, achievements, graduation).
6. Time & seasons: the machine feels inhabited.
7. Microinteraction polish: press states, window-open, keyboard-backlight breathing.
8. Hidden depth: rare boots, Konami, playable credits.

## Cross-track dependencies

- #82 (P4 ES8311) is secretly a charm prerequisite: all sound charm is T-Deck-only until it lands.
- #129 (OOBE) supplies the console's name and the first-minute tone. #131 (profiles) supplies "good morning, <name>" and birthdays. #135 (string table) is the vehicle for the voice. #130 (idle/attract) intersects time & seasons. #21 (easter eggs, shipped) is the foundation hidden-depth builds on. #113 (kinetic scroll) is charm that already shipped as perf.

## Comments (1)

### nikola-j — 2026-10-18

New sub-issue: #237, a busy indicator. Owner, 2026-10-18: the OS-wide animation and feedback pass covers #146 (press states, window open, the pick-up lift), #141 (tap sounds, "a bit like Nintendo") and #237 (waiters).
