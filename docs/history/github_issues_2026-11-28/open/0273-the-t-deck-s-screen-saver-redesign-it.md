# #273 — The T-Deck's screen saver: redesign it

- **State:** OPEN
- **Labels:** maturity:idea, area:tdeck, area:charm
- **Author:** nikola-j
- **Created:** 2026-11-23
- **Updated:** 2026-11-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/273

## Description

**Logged 2026-11-23 (owner):** the screen saver is very ugly on the T-Deck. Redesign it.

**What it is today.** The idle ladder's SAVER rung (`runtime/shell/idle_ladder.py` `Saver`, its page `runtime/shell/overlay_ui.py`; the ladder is `native/moy_kernel/moy_idle.c`) shows, on the fullscreen boards (T-Deck, Guition S3), a cover cycle every 6 s: a black screen, a small clock in the corner, and one cart's cover with its title. The desk boards show their wallpaper cart instead. Off by default (Settings → Saver after).

**What's wrong with it on the T-Deck:**
- a flat black screen, with none of the theme's look or the console's wallpaper;
- carts with no cover show as a lone title in the middle of the black ("Bench", "Bench Lua"), so most of the cycle is an almost empty screen;
- test fixtures and benches are in the cycle, not only games a person would want to see;
- the clock is small and lost in the corner;
- nothing moves between the 6-second steps.

**Direction (to design):** a saver that looks like the console: the theme's ground or the home's wallpaper, a clock that reads from across a room, covers that fill the screen with some motion, and only carts worth showing (games with covers). It must stay cheap on the S3's frame budget, and never draw over a running cart.

## Comments (1)

### nikola-j — 2026-11-23

**2026-11-23 (owner):** the target is a modern console's screensaver: one that shows nice stuff, not a list of carts. Think of the ambient screens on current consoles and TVs: full-screen art with slow motion (pans, crossfades), the clock large and calm, and the content chosen to look good (game art, the user's own drawings and photos from Paint and Storybook, themed scenes) rather than every cart in the store.
