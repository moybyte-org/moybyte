# #46 — UI/shell overhaul: desktop layout, status bar, dock, icons, input discoverability

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-06-29
- **Closed:** 2026-06-29
- **URL:** https://github.com/moybyte-org/moybyte/issues/46

## Description

## UI / shell overhaul: desktop layout, status bar, dock, icons, input discoverability

Umbrella issue for the shell-polish items surfaced during the first real test pass (host #28/#25/#22 + device). The individual features landed and work; this is the holistic "make it feel right" pass.

### Confirmed findings (from testing)
1. **Top status strip obscures wallpaper content.** With an *animated* wallpaper, the strip (clock + pips) sits over text/art in the wallpaper and hides it. Either reserve a safe area, make the strip translucent/auto-hide on the desktop, or have wallpapers draw below a known band.
2. **Bottom dock is mostly useless on the desktop (launcher).** home/code/draw/map/run/settings only make sense *inside* a cart. On the home screen the dock wastes a row. Hide it on the launcher (or replace it with launcher-relevant actions: NEW/DUP/DEL/sort/search).
3. **Rearrange the desktop buttons** into a better layout overall (the NEW/DUP/DEL placement + the dock split).
4. **Editor toolbar icons need color / a redesign (#25 follow-up).** The CODE editor's icons read well, but **edit / paint / map / blocks** glyphs are "kind of meh" — consider color (the set is currently 1-bit) or clearer pictograms so each tool is instantly recognizable.
5. **Web view is a bit small (#22).** The browser renders the 320×240 canvas at a small scale; add a CSS upscale / zoom control / "fit window" so it's comfortable on a laptop.

### Input discoverability (related to #42)
6. **Controls aren't discoverable.** In the host sim, **arrows move the cursor (trackball)** while **WASD is the d-pad** and **Z/X are A/B** — testers reach for arrows to move a game character and nothing happens. Show an on-screen control hint (per-cart or a first-run overlay), and/or also accept arrows as the d-pad in gameplay. Feeds the unified-input work (#42) + the on-screen touch gamepad.

### Add more as it comes up
This is the running list — fold further shell/UX papercuts in here rather than spawning one-offs.

Related: #28 (desktop shell — shipped, this is its polish), #25 (button icons — shipped, color follow-up here), #22 (web view scale), #42 (input across form factors), #39 (responsive resolution).

## Comments (4)

### nikola-j — 2026-06-27

🔎 Concrete discoverability finding (owner couldn't find DEL): the home-screen **management buttons NEW/DUP/DEL** are 26×12px **icon-only** buttons jammed at the very top-right edge of the status strip (`_NEW_BTN`/`_DUP_BTN`/`_DEL_BTN` at y=1), so they're effectively invisible — "can't find the menu buttons." Plus the select-then-DEL model (highlight a cart with the trackball, *don't* tap = open) isn't obvious.

For the overhaul: make cart management findable — e.g. bigger/labeled buttons, a "manage" mode, or long-press/select affordance on a cart icon. This + the earlier #46 items (icon color, button rearrange, the dock/status work already shipped) are the launcher-UX pass.

### nikola-j — 2026-06-28

## Unified bar shipped + device-tested (this session)
Replaced the launcher status strip **and** the in-cart labeled dock with ONE 18px bar, icon-only, on both screens: mode switchers (home·edit·paint·map·blocks) left, clock·wifi·batt·gear right, new·dup·del on home. **DEL is now discoverable** (same spot both screens). Icons are 16×16 **editable sprites** — themeable via **Settings → EDIT ICONS** (live re-theme). Device-tested: looks good.

**Icon polish — parked (fine for now).** The default 16×16 set reads clearly; GEAR is the weakest glyph. Repaintable via EDIT ICONS or a future pass.

## New UX gap: Settings is unreachable from inside a cart
The gear is *drawn* in the in-cart bar's right cluster but only **hit-tested on the launcher** (`_launcher_pointer` → `open_settings`); the desktop (running-cart) pointer handler doesn't wire `_BAR_GEAR` → `open_settings`, so tapping it in a cart does nothing — illogical. Fix is small: hit-test the gear on the desktop screen too (and/or surface Settings via the deferred #52 dropdown).

Keeping #46 open as the UX tracker for: **icon polish** + **settings-from-cart**.

### nikola-j — 2026-06-28

Settings-from-a-cart is now FIXED (commit on master): the in-cart bar's gear was drawn but inert (Settings was only hit-tested on the launcher). The gear now opens Settings from a running cart, and Back/B **resumes the cart** rather than stranding you at the launcher (HOME still always goes home). Remaining #46 item: **icon polish** (the default 16×16 set is fine; GEAR is the weakest glyph — repaintable via Settings → EDIT ICONS).

### nikola-j — 2026-06-29

Closing — the shell overhaul shipped and was device-tested.

- **One unified 18px top bar** on both screens: mode switchers (home·edit·paint·map·blocks) left; clock·wifi·batt·gear right; new·dup·del on home. **DEL is now discoverable** (same spot on both screens).
- **Themeable icons** — the bar's glyphs are 16×16 editable sprites, re-themeable live via **Settings → EDIT ICONS**.
- **Settings reachable from inside a cart** — the in-cart gear was drawn but inert; it now hit-tests to `open_settings`, and Back/B resumes the cart instead of stranding you at the launcher (HOME still always goes home).

The only leftover is cosmetic — the default GEAR glyph is the weakest of the set and is repaintable via EDIT ICONS. If you want that tracked, say so and I'll file a tiny "icon polish" issue rather than keep this umbrella open for it.
