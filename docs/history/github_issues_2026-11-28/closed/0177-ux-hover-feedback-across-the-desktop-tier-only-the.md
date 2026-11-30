# #177 — UX: hover feedback across the desktop tier (only the launcher + cards grids have it today)

- **State:** CLOSED
- **Labels:** area:input, maturity:prototype, area:wm
- **Author:** nikola-j
- **Created:** 2026-07-31
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/177

## Description

## What

The shell draws **hover feedback in exactly two places** — the launcher/Library
grid (`LauncherHomeLayer.handle_pointer` moves `ws.launcher.sel` to the tile under
the cursor) and the "Make it mine" cards surface (`cards_layer.py:259`,
`self.msel = ci  # hover highlights`). Everywhere else the UI is inert under a
mouse: desk icons, window strip buttons (minimise/maximise/close), taskbar chips,
Settings rows, Editor tab ladder, Appearance cards/tabs, file grids.

On the handheld tiers that is correct — there is no hovering pointer, and the
redraw gate's audit note says so ("no content surface draws hover feedback",
`wm_windowed.py`). On the **windowed/desktop tiers the mouse IS the cursor**
(arrows became menu navigation, 2026-07-31), so a desktop full of controls that
never acknowledge the pointer reads as broken rather than minimal.

Owner framing: *"hover effects, they are very effective in pico8"* — PICO-8's
shell is a good reference for how little it takes (a one-shade lift + the cursor
doing the rest).

## Why now

Two enablers landed on 2026-07-31, so this is no longer blocked:

* the browser reports an **idle pointer** (`{"type":"hover"}` in
  `web_view.apply_events`; the page previously dropped `pointermove` unless a
  button was down, so even the two existing hover surfaces were dead on the web);
* the surface model treats a position-only pointer change as a repaint signal,
  so hover feedback survives skip-draw (`wm_windowed._surface_signals`).

## Scope (suggested slices, most-pointed-at first)

1. **Desk icons** — they already have a hit-testable rect list (`_icon_rects()`)
   and no pointer input at all today. Best first slice: judge the feel here.
2. **Window chrome buttons** — minimise/maximise/close + the resize grip; the
   most PC-like affordances on the tier, currently indistinguishable until clicked.
3. **Taskbar chips**, then **Settings rows**, **Editor tabs**, **Appearance
   cards/tabs**, **file grids**.

## Design constraints

* **Theme-driven, not hardcoded:** a hover token per theme family and variant
  (`chrome.THEMES`, dark AND light) — a fixed lift is invisible in some
  colorways. See `docs/visual_identity_v1.md` §4.3's semantic roles.
* **Tier-gated:** hover styling should not exist on the fullscreen handheld
  tiers (no hovering pointer there; it must cost them nothing, the L6 pattern in
  `docs/surface_model_v1.md`).
* **Repaint cost is real:** hover repaints while the mouse MOVES. Today that is
  a set-level epoch (everything re-ships). Ideally a hover change touches only
  the hovered surface's gen — a natural Class A attribution follow-up.
* **Distinct from selection:** the launcher already MOVES SELECTION on hover.
  Whether hover should preview-select (today) or be a separate lighter state is
  a product call — worth settling before spreading the pattern.
* Keyboard nav must keep working: a parked cursor must not fight arrow-key
  selection (the existing `_lhover` guard only reacts when the position changed).

## Not in scope

Cursor art/shape changes per control, tooltips, animation/transitions.

## Comments (3)

### nikola-j — 2026-08-20

**The machinery this issue needs SHIPPED on 2026-08-19 (`efb8734`, the widget-state phase of the UI refactor) and has ZERO shell consumers.** This is now a wiring job, not a build job.

`runtime/ui.Hits` grew the full interaction pump:

- **`add(rect, verb, arg)`** during the draw, so the paint pass IS the tap map (and `HITS_DEBUG` raises on a duplicate `(verb, arg)`, because `state_of()` would otherwise be ambiguous);
- **`pointer_frame(px, py, pointer)`** — ONE pump for hover AND pressed, returning True when either changed, so a surface marks itself dirty exactly when the cue moved. It already encodes the constraints this issue lists: **hover requires a POINTING cursor** (`visible or hovering, and not down` — touch never hovers, so the handheld tiers cost nothing, which is this issue's tier-gating requirement satisfied by construction); the press EDGE picks the target and `pressed` clears while the finger is outside the rect it went down on; coordinates are **surface-local**, which was its own shelf bug; and hover/pressed ids persist across `clear()` and re-resolve against fresh rects, which closes the stale-after-relayout case.
- **`pointer_leave()`** — the router's obligation when it stops feeding a surface, returning True only if something changed, so a stale cue costs exactly one repaint and an already-quiet surface costs none.
- `ui.row` / `ui.cell` / `ui.tab_row` all take `hits=` and register themselves.

And it is explicit about the boundary this issue flags under "Distinct from selection": **the pump deliberately does NOT own hover-as-SELECTION.** A surface whose hover moves the selection (Settings rows, the file grids) is doing app state and keeps its own glue. So the launcher's existing preview-select behaviour is not what spreads — the lighter state is.

**Nothing in the shell calls any of it.** At HEAD, `hits=` is passed only from `tests/`; `ui.Hits()` is constructed in exactly two places (`calc_app.py`, and `settings_layer`'s Bluetooth panel), and `ui.Hits.pointer_frame`/`pointer_leave` have **no caller in `runtime/` at all** — `file_widgets.FileGridView` has its own index-returning twin of the same contract, and `launcher_layer.pointer_frame` is an unrelated method that happens to share the name.

So the scope list in this issue is unchanged, but each slice is now "register rects in the draw, call `pointer_frame` in the pointer handler, style on `hits.state_of(...)`" rather than new machinery. The two remaining design calls this issue already names are still calls: the **hover token per theme family and variant** (`chrome.THEMES`, dark AND light — a fixed lift is invisible in some colorways), and **preview-select versus a separate lighter state**.

One net worth knowing before touching it: the shell has 87 pixel goldens × 5 configs plus 300 sub-surface hashes now, and **the 320×240/1× baseline does not exercise the toolkit** (`_base`-guarded draw paths) — verify hover styling on the windowed / fs3 / 480×320 configs, because a green T-Deck row proves nothing.

### nikola-j — 2026-09-20

## The infrastructure landed; the rollout did not (2026-09-20)

This issue's premise — hover feedback "in exactly two places" — is no longer the shape of the problem. What exists now:

- **A state ladder with hover in it.** `ui.py:34` documents `disabled > pressed > hot > on > hover > rest`, and `ui.HOVER` is a real state (`ui.py:170`) that loses to every semantic state, which is the right precedence.
- **Themed.** `skin.py` carries `_ui.HOVER` entries for ~8 widget kinds (`:90, 99, 113, 126, 146, 154, 162, 170`).
- **Pointer plumbing on both pointer-bearing tiers.** `pointer.hovers` is set by the host driver (`host_api.py:326`) and by the web input path (`web_input.py:79`); `widgets.py:184` notes it is set by whoever feeds a hover, so a console inherits its own answer. Touch tiers never hover by construction, so the handheld correctness this issue was careful about is preserved without a per-board branch.
- **One consumer.** `file_widgets.py:252` pumps hover and pressed from a single pointer sample and feeds `ui.cell_state(i, hover, pressed)`; a pointer that is down never hovers (`:267`).

So what is left is not design, it is **wiring the named surfaces to a mechanism that already exists**: desk icons, the window strip buttons (minimise/maximise/close), taskbar chips, Settings rows, the Editor tab ladder, and the Appearance cards/tabs. Each is a `cell_state` call plus a pointer pump on a surface that already knows its own row/cell geometry.

### nikola-j — 2026-11-01

Folded into #242. The hover state exists (runtime/ui.py), and what's left of the rollout is #242's row for hover over an unfocused desk window, plus the surfaces still moving onto the engine under #243.
