# #52 — Picotron-style dropdown menu in the top bar (overflow/system actions)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-28
- **Updated:** 2026-07-07
- **Closed:** 2026-07-07
- **URL:** https://github.com/moybyte-org/moybyte/issues/52

## Description

## What
A dropdown menu opened from the unified top bar (#46) — tap the home/logo icon or a dedicated `≡` glyph — for actions that don't warrant a permanent bar icon. Picotron's system-menu model.

## Contents (proposed)
- **System (always):** Settings, Edit Theme (repaint the icon sheet, #46 Stage 2), About, Reboot.
- **Per-cart (when a cart is open):** Restart cart, Delete cart, (later: Share).

## Why
The bar now shows the common mode switchers (home/edit/paint/map/blocks) + status (clock/wifi/batt/gear) as icons — that covers the frequent actions (TIC-80 model). A dropdown is for the *overflow*: rarely-used or destructive/system actions, kept off the always-visible bar so it stays minimal and kid-clean.

## Status: backlog ("do at some point")
Not blocking. The common actions are already one tap on the bar; until this lands, Stage-2's "Edit Theme" entry lives in the Settings screen.

## Notes
- Needs a lightweight popup/overlay primitive in the shared console (drawn on top, dismiss on outside-tap / ESC), reusable for future menus.
- Touch + trackball + keyboard navigation, host == device.

Related: #46 (unified bar), #51 (bar-as-a-cart, deferred).

## Comments (3)

### nikola-j — 2026-06-29

**Implemented + on master** (`dd2e6d8`, merged `d0be52e`). Built from the TIC-80 / Picotron / PICO-8 research posted earlier.

- A reusable **`Popup`** primitive + a top-bar **≡ dropdown** (left-most bar icon, Picotron-style). **SYSTEM** group (Settings / About / Reboot) always; **CART** group (Restart / Delete) prepended only when a cart is open (omitted otherwise).
- One moving cursor driven uniformly by touch (tap-row = move+select) / trackball / keyboard (Up/Down/Enter); **outside-tap / ESC / B** dismiss; ≡ toggles. Modal overlay; **closed = zero behavior change**.
- Left-anchored panel under the bar, 12px rows, bright-highlight selected row, dim headers + 1px group separator (per the brief). ≡ drawn via the `_glyph` bitmap (not the themeable IconSheet) so an older saved `system_icons.kgfx` can't blank it. Reusable for #55 (system-as-cart).
- Integration: the bar row was reconciled to **6 switchers** (≡, home/edit/paint/map/blocks/music) since the music editor #50 landed alongside. host == device; device reboot hook (`machine.reset`) injected into `kid_runtime`. 620 host tests (+20).

**Note:** the **Reboot** action runs a safe host stub and is **unverified on hardware**.

**Device smoke-test:** tap ≡ on the launcher and inside a running cart → confirm SYSTEM items (Settings / About) work, the CART group appears only with a cart open (Restart re-runs, Delete removes), and **Reboot actually resets the device**. Left open for that pass.

### nikola-j — 2026-07-06

**Largely subsumed** by the v0.5 zoned top bar (`docs/shell_ux_v1.md` §5): the bar follows the macOS menu-bar model — a LEFT zone the active app populates (its toolbar/tabs) + an OS-owned RIGHT zone (status shortcuts + a context X). System actions live in the app's left zone or the OS right zone, so a separate Picotron dropdown may not be needed. Revisit only as an "overflow" affordance if an app's tools can't fit the left zone on 320×240.

### nikola-j — 2026-07-07

Subsumed by the shipped zoned bar (`f04b085`, macOS-menu-bar model: OS-owned right zone + an app-lent left zone) and the right-anchored ≡ system-menu dropdown. The code/blocks/music editors were unified into the same bar, so the 'does the left zone hold an app's tools' question is answered. Closing; re-file if a specific overflow menu is still wanted.
