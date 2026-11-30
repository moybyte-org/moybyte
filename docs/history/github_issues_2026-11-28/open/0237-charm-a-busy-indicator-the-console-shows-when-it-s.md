# #237 — Charm: a busy indicator — the console shows when it's working

- **State:** OPEN
- **Labels:** maturity:idea, area:wm, area:charm
- **Author:** nikola-j
- **Created:** 2026-10-18
- **Updated:** 2026-10-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/237

## Description

# Charm: a busy indicator — the console shows when it's working

**Status:** OPEN — idea. Sub-issue of the charm tracker (#140).
**Relates to:** #146 (microinteractions — the same frame-budget bar), #141 (a sound may mark the end of a long wait), #58 / #66 (frame budgets), the T-Deck keyboard-backlight "breathe" in #146.

## One line

When something takes long enough to notice — a cart loading, a store sync, an OTA download, a compile, a theme switch, a save — the console says so with one consistent waiter, instead of a frozen frame that looks like a hang.

## Shape

- **One waiter, every surface.** A single toolkit verb (`ui.busy(...)` or a Workstation service) that the shell, the editors and carts (Python, Lua, compiled) all reach, drawn by the one engine and styled by the theme (its shape, ink, depth) — never a per-app spinner.
- **Thresholds, not flicker.** Nothing for a wait under ~150 ms; an indeterminate waiter after that; a determinate bar when the work knows its progress (downloads, sync, OTA). A wait that ends before the waiter appears paints nothing.
- **Where it lives.** In place when a control triggered it (the button becomes its waiter); in the bar or a centred card for a whole-screen wait (boot, cart load); a toast for background work.
- **Cheap by construction.** It animates only its own small rect at a capped cadence, through the existing invalidation (surface_model_v1 §4), so the frame around it stays idle. A blocking wait on the VM thread (an import, a flash write) needs the waiter driven from where frames still run — that's the design question.

## Context

Owner, 2026-10-18: the OS will want an animation pass at some point — press states on buttons, a waiter when something needs waiting, a pick-up "lift" on dragged windows and cards, and sounds on taps "so it's a bit like Nintendo". #146 and #141 hold the other parts; this is the missing one.
