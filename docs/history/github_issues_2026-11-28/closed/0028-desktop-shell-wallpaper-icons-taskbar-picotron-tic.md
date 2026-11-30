# #28 — Desktop shell: wallpaper + icons + taskbar (Picotron/TIC-80 style), with working wallpaper switching

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/28

## Description

## Goal

Turn the home screen from a flat cart-grid launcher into a small **desktop OS**, modeled on Picotron and TIC-80: a **wallpaper**, **icons** for carts/tools, a persistent **taskbar/dock** to switch between the tools (cards, code, draw, music, run), and a **Settings** app. Settings is mostly mocked for now **except wallpaper switching, which must actually work**.

This is the "fantasy workstation" framing from `KidCode_Console_Plan_v0_4.md` made literal, and a natural evolution of the shared console (#17). It pulls together threads from #15 (icons / pre-literate UX), #16 (music editor), #24 (code editor), and #25 (icon set).

## Research: how the references work & look

### Picotron (Lexaloffle "fantasy workstation") — the desktop metaphor
- Boots to a real **desktop environment**: wallpaper + draggable windows + a **slide-out tooltray** pulled down from the top edge for frequently-used files/widgets, plus **tabbed workspaces** (virtual desktops).
- **Everything is a cartridge**, including the desktop itself — **wallpapers and screensavers are just cartridges** (`.p64`) that run fullscreen. You can ship/make your own live wallpapers, icons, widgets.
- **How the wallpaper is actually implemented** (from the manual + the taxicomics "first Picotron cartridge" video the wallpaper how-to is built around): a wallpaper is **a normal fullscreen cart with a draw loop** — so it can be static *or* animated/interactive (the cheatsheet wallpaper even shows hover tooltips). Wallpapers are dropped into a **discovery folder** (`/appdata/system/wallpapers`, parallel to `…/themes` and `…/screensavers`); the WM **auto-discovers** them and lists them in **Settings** (Picotron menu → settings), where the user picks one and the choice persists.
- Built-in tools (code, gfx/sprite, tile-map, **SFX**, **music tracker**) are themselves windowed apps written in Picotron, each running in a tabbed workspace; a tab = one file/process. File browser + terminal too.
- ~480×270, richer customizable palette, mouse + keyboard first.
- **Takeaway for us:** the *home = wallpaper + icons* metaphor and "wallpaper is a cart" are exactly right. Full draggable/overlapping windows + multi-workspace WM is **too much** for a 320×240 handheld with trackball/touch — skip it.

### TIC-80 (fantasy console) — the editor-switching metaphor
- Hub is a **console** (type `run`, `load`, `edit`); editors are a fixed set switched by a **top toolbar of mode icons** and hotkeys: **CODE / SPRITE / MAP / SFX / MUSIC** (`ALT+1..5` / `F1..F5`, `Ctrl+PgUp/PgDn` to cycle).
- Fixed 240×136, fixed 16-colour palette. No desktop/wallpaper — it's spartan and fast.
- **Takeaway for us:** the **persistent tool-switcher** (one tap to jump between code/draw/music for the *current* cart) is the interaction we want for the taskbar. We don't want a typed console — kids can't read/type commands yet (#15).

### Synthesis for KidCode
Borrow **Picotron's desktop** (wallpaper + cart icons + dock) for the *home*, and **TIC-80's tool tabs** (the dock) for *switching editors* once a cart is open. Icon-first, no text commands.

## Proposed UI/UX (320×240, KID64 palette, petme128 8×8 font)

### Home = desktop
- Wallpaper fills the screen (behind everything).
- Carts shown as **icon tiles** (reuse each cart's sprite/thumbnail; ties to #25), with `+ new` as an icon.
- A persistent **dock/taskbar** along the bottom with the tool set + Settings.
- A thin top status strip (battery/clock placeholders + gear) that the wallpaper shows through.

```
┌────────────────────────────────────────┐
│ ☼ KidCode                     🔋  ⚙     │  status strip (wallpaper behind)
│                                          │
│    [🐱]      [🚀]      [🎨]              │  cart icons on the wallpaper
│    Pet      Runner     Paint             │
│                                          │
│    [⭐]      [➕]                         │
│   Catcher    new                         │
│                                          │
├────────────────────────────────────────┤
│  📁     </>     ✎      ♪     ▶     ⚙    │  DOCK / taskbar
│ files   code   draw  music  run   set    │
└────────────────────────────────────────┘
```

### Open a cart → dock stays, center swaps to the active tool (TIC-80 style)
- Tapping a cart opens it; the dock persists so a kid hops **code ⇄ draw ⇄ music ⇄ run** in one tap — no back-tracking through menus.
- These map onto the **existing** `menu_view` sub-views (`cards`/`code`/`paint`) plus `run`; `music` is the #16 editor when it lands (greyed-out until then).

### Settings app — wallpaper functional, rest mocked
```
┌────────────────────────────────────────┐
│  ⚙  Settings                       ✕    │
│                                          │
│  Wallpaper   ◀   [ stars ]   ▶    ✅    │  ← FUNCTIONAL (persists)
│  Volume      ◀   [ ▮▮▮░░ ]   ▶   (mock) │
│  Brightness  ◀   [ ▮▮▮▮░ ]   ▶   (mock) │
│  Name        [ ALEX ]             (mock) │
│  Theme       ◀   [ night ]   ▶    (mock)│
└────────────────────────────────────────┘
```
- **Wallpaper picker works**: cycle through available wallpapers and apply immediately + persist.
- **Wallpaper = a fullscreen cart with a draw loop** (Picotron model — see research). Don't special-case it as a static image: the desktop renders the selected wallpaper cart **behind** the icons/dock each frame, which gets us animated/live wallpapers for free. This reuses the cart-run machinery already in `console.py` — `Workstation._start()` compiles a cart and grabs its `_init`/`_update`/`_draw`; a wallpaper is just "a cart whose `_draw` we call as the background layer" (run its `_update` too if we want it live, or only `_draw` to keep it cheap on-device).
  - **Discovery:** scan carts of type **`"wallpaper"`** (the type already exists in `console._TYPE_COLOR`) — KidCode's equivalent of Picotron's `/appdata/system/wallpapers` folder.
  - **Fallback:** a couple of built-in solid/gradient KID64 fills so there's always a valid choice with zero wallpaper carts installed (and a cheap option for the device).
  - **Persist** the chosen wallpaper id to a **new system-level config** (today config is per-cart only — `cart["cfg"]`/`save_config`); add a tiny global store (e.g. `system.json` via `kid_carts`, written through the same `with_sd_live` path as cart saves so the device SD constraints are respected).
- Other rows render as real controls but are **no-ops for now** (clearly "coming soon"), so the layout/UX is proven without committing to the backends.

## How this maps onto the current code
- `runtime/console.py` → `Launcher` becomes the **desktop** (wallpaper draw + icon tiles + dock). `Workstation.screen` today is `"launcher" | "desktop" | "menu"` — note "desktop" currently means *running cart*; this issue redefines the **home** as the desktop, so the screen/state names likely need a cleanup pass.
- The **dock** is a persistent strip that calls the existing `set_menu_view(...)` / `run_code()` / `go_home()` — it's mostly a re-presentation of flows that already exist, not new editors.
- **New: a system config** (wallpaper choice, later volume/brightness/name) separate from per-cart `cfg`. Add load/save in `runtime/kid_carts.py`; wire writes through `Workstation._with_sd` so the device path stays safe.
- Keep it **backend-agnostic**: host (`host_app.py`) and device (`kid_runtime.py`) both get it for free since they share `console.py` (re-staged into firmware `modules/` at build).
- Respect the **device input + SD constraints** in CLAUDE.md (trackball/touch/1-byte keyboard; no panel flush during SD ops).

## Scope / acceptance
- [ ] Desktop home: wallpaper layer + cart **icon** tiles + `+ new`.
- [ ] Persistent **dock/taskbar**: files(home) · code · draw · music(greyed til #16) · run · settings.
- [ ] Dock persists while a cart is open; one-tap tool switching (reusing `menu_view`).
- [ ] **Settings app** with the full row layout (mock controls OK).
- [ ] **Wallpaper switching is functional** and **persists** across reboots (system config).
- [ ] Wallpaper rendered as a **fullscreen cart draw loop** behind the desktop (Picotron model), reusing `Workstation._start()`/`_draw`; discovered from `"wallpaper"`-type carts, with built-in fill(s) as the zero-cart fallback.
- [ ] Decide host vs. device cost: do wallpaper `_update` (live) or `_draw`-only (cheap) on-device — guard so a heavy wallpaper can't starve the desktop loop.
- [ ] Works on **host and device** (shared `console.py`); honors SD/keyboard constraints.
- [ ] Decide naming cleanup for the overloaded `screen == "desktop"` state.

## Related / out of scope
- Related: #15 (icons everywhere), #25 (icon set), #16 (music editor — the `music` dock slot), #24 (code editor), #17 (shared console this builds on).
- **Out of scope (Picotron features we deliberately skip for v1):** draggable/overlapping windows, multiple workspaces, a typed terminal, and **kid-authored** wallpaper carts (ship a built-in set first — note the built-ins *can* already be live/animated since a wallpaper is just a cart).

## References
- Picotron User Manual: https://www.lexaloffle.com/dl/docs/picotron_manual.html
- Picotron product page: https://www.lexaloffle.com/picotron.php
- "Exploring Picotron" (walkthrough w/ screenshots): https://moddedbear.com/exploring-picotron/
- Picotron Wiki — Window Manager: https://picotron.fandom.com/wiki/WM
- TIC-80 Hotkeys (editor modes/toolbar): https://github.com/nesbox/TIC-80/wiki/Hotkeys
- TIC-80 manual: https://github.com/nesbox/TIC-80/wiki
- **Wallpaper-as-cart implementation** — "Your first PICOTRON cartridge in 10 minutes", taxicomics Gamedev Cave: https://www.youtube.com/watch?v=iV6Ky3MOFT4
- Picotron wallpaper how-to / cheatsheet (BBS): https://www.lexaloffle.com/bbs/?tid=148273 (manual: wallpapers are `.p64` carts in `/appdata/system/wallpapers`, auto-discovered, selected in `settings`)

## Comments (2)

### nikola-j — 2026-06-26

**Implemented + on master.** Picotron-style desktop shell: paged 4×2 cart-icon grid; a wallpaper-cart backdrop (reuses wallpaper_space/ocean, with a solid fallback); top status strip (clock + cart name + wifi/battery pips + NEW/DUP/DEL); bottom dock (home/code/draw/map/run/settings); a Settings app with **functional + persisted wallpaper switching** (system.json store). 295 tests. UX defaults flagged for you (see below). Left OPEN for your on-device test.

### nikola-j — 2026-06-26

✅ **Core verified** — wallpaper backdrop, icon grid, taskbar, and persisted wallpaper switching all work (owner: "it's fine").

Polish items from the test pass (status strip obscures animated-wallpaper content; bottom dock is wasted on the launcher; rearrange the desktop buttons) are gathered into the **UI/shell overhaul #46**. Closing #28 as shipped; the layout refinement lives in #46.
