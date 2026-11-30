# #216 — Editor: cross-tab state leak — rendering the Map tab changes what the Scene tab draws

- **State:** CLOSED
- **Labels:** maturity:spec, area:editor, build:host
- **Author:** nikola-j
- **Created:** 2026-09-01
- **Updated:** 2026-09-18
- **Closed:** 2026-09-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/216

## Description

`tests/test_shell_goldens.py` re-opens the Editor for every tab specifically so the
surfaces are independent — the comment on `_surface_plan` reads *"re-open per tab: no
cross-tab state"*. That is not true: rendering the **map** tab changes what the
**scene** tab draws afterwards.

## Repro / evidence

Config `big_800x480_fs3_dark`, editor cart `Star Catcher`, harness quiesce applied
(`_quiesce` before every frame, exactly as `_render` does):

- Render the tab plan in order (`... paint, map, scene ...`), change the map editor's
  default zoom rung, and `editor_scene` moves — **55,974 pixels**, the world-view
  rectangle's dark-blue field changing size.
- Render **only** the scene tab (`open_in_editor` -> `set_menu_view("scene")`) under the
  same two builds: **0 differing pixels**.

So the scene surface has no dependency on the map editor's own metrics — the draw path
(`scene_editor_ui.py:628-660`) uses only `se.cam_x/cam_y`, its own `scale` and its own
`_sv_area()`. The difference is state left behind by the map tab.

`TABS` renders `map` immediately before `scene`, which is why this is visible at all.

## Why it matters

- It makes one golden surface a function of the surface rendered before it, so an
  unrelated map-editor change silently moves `editor_scene` and the re-baseline reason
  looks wrong. It cost a full investigation to attribute (initially misread as an
  achievement toast, because a hand-rolled repro omitted `_quiesce`).
- It only shows on the LARGEST config, which is the shape of a layout/bounds leak rather
  than an editor-state one. `block_editor_ui.py:477` calls `su.relayout_bounded(right)`
  on the SCENE ui for its size-gated sprite pane, and `MapEditorUI.relayout` rebuilds
  `MapLayout` — one of those paths is likely leaving the scene layout bounded when the
  scene tab is entered directly afterwards. Not root-caused.
- Whatever a kid does in the Map tab should not change how the Scene tab draws.

## Suggested fix

Either make `open_in_editor` rebuild every editor UI's layout (so a tab genuinely starts
clean), or have the scene editor re-derive `_sv_area()` on entry rather than inheriting a
bounded rectangle. Then drop the golden's comment claim or pin it with a test that renders
`scene` alone and after `map` and asserts the two are identical — that assertion is the
real guard and it is two lines.

Found while replacing the map editor's fit-a-fixed-cell-count default with a fixed map
field size (seed-cart asset pass, 2026-09-01). Related: #215.

## Comments (1)

### nikola-j — 2026-09-18

Fixed on `dev`. `EditorApp._relayout_tab` (`7c0e501`) rebuilds the ENTERED tab's own layout from the live canvas, so whatever a tab inherits it re-derives before it draws — the class, not the map→scene pair. `fdf334c` followed for the Code tab, which re-derives without moving the view.

Root cause was as the body suspected but not where it guessed: the Blocks+Scene workspace binds `ws.scene_ui.layout` to its right pane and nothing unbound it, so a Scene tab entered afterwards drew into a rect of NEGATIVE width at 800x480/3x.

Guard: `tests/test_shell_goldens.py::test_editor_tabs_render_independently` — every ORDERED PAIR of tabs, accumulating on one workstation, against each tab rendered alone. That is the two-line assertion the body asked for, generalised. Passes.
