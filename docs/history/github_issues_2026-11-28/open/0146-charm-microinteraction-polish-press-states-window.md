# #146 — Charm: microinteraction polish — press states, window-open, light as a voice

- **State:** OPEN
- **Labels:** maturity:idea, area:wm, area:charm, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/146

## Description

# Charm: microinteraction polish — press states, window-open, light as a voice

**Status:** OPEN — idea. Sub-issue of the charm tracker (#140).
**Relates to:** #113 (kinetic scroll — charm that already shipped as perf; the bar this raises), #86 (launcher perf budget the press states must respect), the keyboard backlight (`0x01 <duty>` I2C — hardware already there), #58 (P4 drag work — same "feels like a real OS" standard)

## One line

The fling physics proved motion = life. The cheap next rungs: launcher tiles do a one-frame press-down, a window opens by scaling up from its icon (a 3-frame genie, not a macOS production), toasts slide instead of appearing — and the T-Deck **keyboard backlight breathes** during downloads and blinks once on achievement. Light as a voice.

## Shape

- **Press states**: selection already exists; add a 1-frame inset/darken on pointer-down for tiles/buttons/chips (theme `dim` token — no new colors). Costs one repaint that's already happening (input edge).
- **Window open/close (desk tier)**: 3–4 frame scale-from-icon on open, scale-to-chip on minimize. Frames are input-driven (a tap just happened); cap total animation ≤ 80ms so it reads as snap, not sludge. Skip entirely under perf-diag / on web view if the recording cost shows.
- **Toasts slide** (the hold-to-exit toast already animates progress — reuse its cadence for slide-in).
- **Keyboard backlight choreography (T-Deck)**: a tiny `ws.glow(pattern)` service over the existing I2C duty command, serviced by the input poller thread (it owns I2C0 — no new bus traffic on the frame loop): breathe during OTA/downloads, single blink on achievement/milestone, off in games. Settings toggle.
- **The bar against scope creep**: every microinteraction must be (a) input-driven, (b) ≤ a handful of frames, (c) deletable without layout change. No idle-time animation lives here (that's #145's gated territory).

## Non-goals

- No cursor trails, no parallax, no easing library — a 3-entry table of hand-picked frames is the whole engine.

## Comments (2)

### nikola-j — 2026-10-18

Owner, 2026-10-18: this is the planned OS-wide animation pass, so no one-off animations land before it. Two more items for it:

- **Pick-up lift.** A dragged window or a moving card raises its shadow a little when it's picked up and settles back on release, over ~120 ms. That's how iOS drag-and-drop and Material elevation behave. Until this lands, a moving window or card keeps its full shadow, so nothing pops (the 2026-10-18 shadows fix). A shadow that shrinks while dragging was rejected because it reads as being pressed down.
- **Waiters.** A busy indicator for anything that needs waiting is tracked separately in #237.

The 2026-10 look's depth (rounded frames, soft shadows, `ui_draw.frame_under`/`cast` with UNDER_* sizes) is the engine this would animate. The press-down state can use the theme's shape and depth instead of the `dim` token.

### nikola-j — 2026-11-26

**Hover and focus: two looks, and focus never follows the pointer** (owner agreed, 2026-11-27).

The rule, like the web's \`:focus-visible\`:

- **Focus** is where A or Enter acts. It keeps the strong look (the accent bar or filled row) and belongs to the keys, the pad and the trackball's steps.
- **Hover** is where the pointer is. It gets a subtle look: a light tint under the row, no accent bar. It never moves focus.
- **A click moves focus** to what it hit, so the two agree after any click.
- **Pointer use fades the strong focus look**, and the next key or pad press brings it back. A mouse-only desk shows only the tint; a pad-only session shows only focus.
- **Touch has no hover.** A tap acts, and nothing stays lit after the finger lifts.
- **One exception, menus:** in the moy menu and context menus, hover may drive the selection, as macOS and Windows menus do, since a menu closes after one choice.

Why not let focus follow the pointer: a mouse resting on the glass would take focus on every twitch, and a pad press (the CoreS3, a browser with a gamepad) would then act on whatever the mouse happens to be over.

Where it goes: the UI library's row look (\`native/moy_ui/\`) and the pointer router (\`runtime/console_input.py\`'s \`handle_pointer\`). The goldens move only for hover states.
