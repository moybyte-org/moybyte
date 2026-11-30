# #55 — Make the system itself a cart(s) — Picotron-style "everything is a process"

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-29
- **Updated:** 2026-07-07
- **Closed:** 2026-07-07
- **URL:** https://github.com/moybyte-org/moybyte/issues/55

## Description

## Vision

Take the v0.4 "everything is a cartridge" identity to its logical end: the **system UI itself** — top bar, launcher, Settings, dropdown menu, editors — runs as **carts** the console loads, rather than as hardcoded chrome inside `runtime/console.py`. This is Picotron's model, where the window manager / taskbar is itself a process.

This is the umbrella for that direction. **#51 (top bar as a cart)** is folded in here as the first concrete instance.

## Candidate system surfaces to "cart-ify"

- **Top bar / taskbar** (was #51) — the unified 18px bar `_draw()`s itself and handles its own taps instead of `console.py` drawing `_draw_status_strip` + icons directly. Highest "make it yours" value. The themeable IconSheet (#46, shipped) already delivers the low-risk slice (repaint icons), short of a full cart.
- **Dropdown / system menu** (#52) — overflow + system actions as a popup; a natural thing for a bar cart to own.
- **Launcher / home screen** — the cart grid itself as a system cart.
- **Settings** — a settings cart.
- (The editors are already separable cores in `runtime/editors.py`, so they're the easiest to host as carts later.)

## The hard parts (the real, shared work)

- **Privilege boundary.** System carts need powers the kid sandbox deliberately forbids: switch screens, open editors, manage carts (new/dup/del), open Settings, read wifi/battery, reboot. Requires a **privileged/system API surface** + a **trust distinction** (system cart vs kid cart) we don't have yet.
- **Crash isolation + lifecycle.** Who loads them; the bar/launcher must **never** take down the console if a system cart throws; default/recovery if a system cart is missing or corrupt.
- **Perf.** Runs every frame; DRAWBRK (#43) showed cart `_update` is only ~1–2ms, so probably acceptable, but it is per-frame interpreter overhead on top of the chrome.
- **Re-does part of #46.** The unified bar + themeable IconSheet just landed hardcoded; cart-ifying the bar partly reworks that.

## Status: DEFER (carried over from #51)

The themeable IconSheet (#46) already delivers most of the "make the bar yours" value at low cost/risk. Turning system surfaces into privileged carts is a sizable architecture change (privileged API + trust boundary + crash isolation) best tackled as **one deliberate "system services as carts" pass** once there's a concrete need — not piecemeal. Revisit then.

Related: #51 (bar-as-a-cart — folded here), #52 (dropdown menu), #46 (unified themeable bar — shipped), #43 (DRAWBRK perf findings).

## Comments (3)

### nikola-j — 2026-07-05

Revisiting per this issue's own DEFER note ("once there's a concrete need").

This session's editor-extraction refactor (block editor -> `BlockEditorUI`, then map
-> `MapEditorUI`, then music -> `MusicEditorUI`, each pulled out of `Workstation` into
its own class with its own state + input/draw methods) wasn't done for this issue --
it was a plain complexity-reduction pass -- but the resulting shape turned out to be
exactly what this issue needs: a self-contained class, one step away from being a cart
with elevated permissions instead of a cart with none.

Wrote up the privilege-boundary design (the system-cart API surface, crash isolation
requirement, and a concrete migration order: bar -> dropdown -> launcher -> Settings,
least to most privileged) in `docs/shell_architecture_v1.md` (§2). It also covers a
linked but separable direction -- a layered compositor for the web view / One-tier
"desktop feel" -- tracked as its own new issue (#73) since it isn't covered here.

Still standing by the DEFER: this doc is groundwork for when there's a concrete need
to migrate the first surface (the bar, per #51), not a signal to start now.

### nikola-j — 2026-07-06

The v0.5 UX spec (`docs/shell_ux_v1.md`, on `refactor/console-layers`) makes this concrete and committed: **Editor and Settings become the first privileged system carts** in an everything-is-a-process model. The shell is a small kernel (compositor + spawn + project store + input routing + run/exit) and every surface — launcher, editor, settings, the running cart — is a process. The OS↔app contract is ~7 verbs (open/present/route/teardown ↔ run/commit/exit) vs the measured 93-member `ws`; privileged carts additionally get `make_system_api` (the §2.2 verb list). This issue's "make the system a cart" vision is now the direction.

### nikola-j — 2026-07-07

Substantially shipped in the v0.5 shell (`f04b085`): everything-is-a-process is real — launcher, the Editor (a launchable **Make** app + project-picker), the Player, tools, and Settings are all processes over a small kernel (`Workstation` = compositor/router + the `FullscreenStackWM` back-stack + spawn + store). Editor/Settings are the first privileged system apps. The remaining piece — the per-surface `make_system_api` capability BOUNDARY (apps stop reaching `ws` directly) — was consciously deferred; it's documented in the archived `docs/history/shell_os_architecture_v1.md` as a future track. Closing the core vision; re-file the capability-boundary work if pursued.
