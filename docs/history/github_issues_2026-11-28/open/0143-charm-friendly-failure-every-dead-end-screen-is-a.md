# #143 — Charm: friendly failure — every dead-end screen is a warm one

- **State:** OPEN
- **Labels:** maturity:idea, area:player, area:charm, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-10-10
- **URL:** https://github.com/moybyte-org/moybyte/issues/143

## Description

# Charm: friendly failure — every dead-end screen is a warm one

**Status:** OPEN — idea. Sub-issue of the charm tracker (#140).
**Relates to:** crash-to-code (shipped 2026-07-23 — the mechanical arc this finishes emotionally), #102/#128 (the "what now?" a hint/docs link answers later), #135 (string table — same audit pass)

## One line

Crash-to-code turned crashes into a doorway; finish the emotional arc. The message a kid should absorb at every failure: **breaking things is part of making things.**

## The inventory (each gets the treatment: warm words + a small visual + optionally one sound)

- **The crash popup**: first-person, blame-free copy ("oops — I tripped on line 12"), the mascot's sheepish pose in the corner, the comedic "bonk". The error TEXT stays exact and technical below the warmth — kids can read real errors, they just shouldn't be greeted by them.
- **The no-open-cart OOPS fallback**, the **cart-error panel** (missing Lua runtime etc.), **SD failure → built-ins degrade** (currently silent — say it warmly), **WiFi down / fetch failed**, **empty shelf / empty search**, **full storage**, **OTA failure** (rollback already saves the day — TELL the kid that).
- Rule of thumb: a dead-end screen must answer, in one warm sentence, "what happened" + "what can I do" — and never in red.

## Shape

- Mostly a copy + layout audit over screens that already exist; the mascot pose + sound hooks ride the sibling sub-issues (degrade gracefully to text-only if those land later).
- Do the audit WITH the #135 string extraction (one pass, two payoffs) and write the tone rules into the voice style guide sub-issue — this issue is that guide applied to failure surfaces.

## Non-goals

- No hiding/softening of the actual error text, no retry-loops that mask real problems, no jokes at the kid's expense.

## Comments (1)

### nikola-j — 2026-10-10

The error, fit and newer-console panels' words are one C table (`native/moy_play/moy_chrome.h`'s THE PANELS' WORDS), written under docs/os_voice_v1.md (branch s4end, d5f0f775, not pushed):
- the crash title names the line;
- a stuck frame has its own title;
- the fit and newer notices end with the next move;
- the crash panel is no longer red.

Moy's puzzled art and the other failure screens in this issue's inventory are not done.
