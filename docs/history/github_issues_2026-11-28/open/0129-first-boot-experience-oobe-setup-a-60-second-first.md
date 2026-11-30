# #129 — First-boot experience (OOBE): setup + a 60-second first-make hook

- **State:** OPEN
- **Labels:** maturity:idea, area:launcher, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/129

## Description

# First-boot experience (OOBE): setup + a 60-second first-make hook

**Status:** OPEN — idea.
**Relates to:** #38 (the WiFi panel it reuses), #20 (guided quests — this is the seed of quest zero), #105 (launcher/home tracker), the Appearance app (theme pick)

## One line

Nothing owns the very first power-on. A one-time sequence — hello → pick a theme → (skippable) WiFi → name the console → a 60-second guided "make the sprite move" moment — turns minute one from "a menu appears" into "I already changed something."

## Why

Every piece already exists (Settings' WiFi panel, the Appearance app's theme/variant chips, the Editor, seed carts); nothing sequences them. First impressions are disproportionate on a kids' product, and the unboxing moment is also the parent's buy-in moment.

## Shape

- **A one-shot flag** in the settings store (`oobe_done`); boot routes into the OOBE app until set. Settings gets a "replay intro" row (also the classroom/reset story).
- **Steps are existing surfaces, lightly wrapped**: theme pick = the Appearance chips; WiFi = the #38 panel with a big SKIP; console name = one text field (feeds the web view page title, ESP-NOW identity later, profile name if profiles land).
- **The hook**: end by opening a tiny dedicated cart in the Editor with a one-line change prompted on screen ("make the cat faster — change the 3 to a 6"), then PLAY. The kid's first minute ends *inside the make loop*, which is the product thesis.
- **Pre-literate**: icon-led steps, minimal text, every step skippable.

## Non-goals (v1)

- No account/registration anything, no forced WiFi, no tutorial longer than ~a minute (that's #20's job).
