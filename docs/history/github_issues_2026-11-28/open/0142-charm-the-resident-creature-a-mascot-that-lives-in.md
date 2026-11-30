# #142 — Charm: the resident creature — a mascot that lives in the machine

- **State:** OPEN
- **Labels:** maturity:idea, area:launcher, area:charm, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/142

## Description

# Charm: the resident creature — a mascot that lives in the machine

**Status:** OPEN — idea. Sub-issue of the charm tracker (#140).
**Relates to:** #5 (the Pet cart — the instinct this promotes into the OS), #131 (profiles — whose creature is it?), #130 (idle policy — a sleeping creature IS the idle state), #100/#76 (web-view bandwidth — idle must stay ~free)

## One line

A tiny creature that *lives in the OS*: naps in a corner of the desk wallpaper, wakes when you type, celebrates the first successful run of a project, looks sheepish beside the crash popup. On the P4 desk tier, its ancestor is **Neko** — the cursor-chasing desktop cat kids show their friends.

## Shape

- **A shell-owned sprite layer**, not a cart: a small state machine (sleep / idle / follow / celebrate / sheepish) driven by events the Workstation already sees (input edges, run-start/run-ok/crash, achievement). Drawn last-before-cursor on the desk tier; on fullscreen tiers it appears only at charm moments (launcher corner, crash card) — never over a running game.
- **The perf contract is the design**: the idle desktop is deliberately free under the redraw gate — so the creature animates ON INPUT (it moves when the world is already repainting) and otherwise sleeps as a static sprite. Sparse dirty-rect blink/breath at most every few seconds, and web-view/idle modes can pin it asleep. A sleeping pet is conveniently a cheap pet.
- **Identity**: one canonical species, palette re-voiced per theme; per-profile naming later (#131). Its sprite sheet lives in the editable system sheet — kids repainting the mascot is a feature, not vandalism (the icon-sheet precedent).
- **Personality floor**: it never blocks input, never speaks in popups, never nags. It reacts; it doesn't demand (the anti-Clippy rule; needs > care mechanics of a real pet stays the Pet CART's job).

## Non-goals (v1)

- No feeding/needs simulation, no dialogue, no multiple creatures, no cart API for the mascot (maybe ever).
