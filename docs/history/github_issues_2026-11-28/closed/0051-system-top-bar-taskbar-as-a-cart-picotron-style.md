# #51 — System top bar / taskbar as a cart? (Picotron-style)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-27
- **Updated:** 2026-06-29
- **Closed:** 2026-06-29
- **URL:** https://github.com/moybyte-org/moybyte/issues/51

## Description

## Question
Should the system top bar (the unified 18px bar from #46 — mode icons + clock/wifi/batt/gear) be a **`.kcart`** rather than hardcoded console chrome, à la Picotron, where the window manager / taskbar is itself a process?

## What it would mean
The bar becomes a cart the console loads as system chrome: it `_draw()`s itself and handles its own taps, instead of `runtime/console.py` drawing `_draw_status_strip` / the icons directly.

## Pros
- Ultimate hackability: a kid (or a theme) could replace the **whole** bar, not just repaint the icons.
- Reinforces the "everything is a cart" v0.4 identity; dogfoods the cart API for system UI.
- Natural home for the "context menu in the bar" idea (also being explored).

## Hard parts / cost
- **Privilege boundary.** The bar needs powers the kid-cart sandbox deliberately forbids: switch screens, open the editors, manage carts (new/dup/del), open Settings, read wifi/battery, reboot. That requires a **privileged/system API surface** + a trust distinction (system cart vs kid cart) we don't have yet.
- **Crash isolation + lifecycle.** Who loads it, what happens if it throws (the bar must never take down the console), default/recovery if the bar cart is missing/corrupt.
- **Perf.** Runs every frame; a cart-based bar adds interpreter overhead — though DRAWBRK showed cart `upd` is only ~1-2ms, so probably acceptable.
- It would partly re-do the work just landed in #46 (unified bar + themeable IconSheet).

## Decision: DEFER
The themeable **IconSheet** from #46 already delivers most of the "make it yours" value at low cost/risk. Turning the bar into a privileged cart is a sizable architecture change (new privileged API + trust boundary + crash isolation) better tackled **after** the unified bar + theming land and we have a concrete need — ideally as part of a broader "system services as carts" pass. Revisit then.

Related: #46 (unified themeable bar), #43 (DRAWBRK perf findings).

## Comments (1)

### nikola-j — 2026-06-29

Folding into #55 ("Make the system itself a cart"). The bar-as-a-cart idea is one instance of the broader Picotron-style "everything is a process" direction — the real work (privileged system API + trust boundary + crash isolation) is shared across the bar, launcher, Settings, and the dropdown menu (#52), so it's better tracked as one umbrella than a bar-only issue. The DEFER decision and the analysis here carry over to #55.
