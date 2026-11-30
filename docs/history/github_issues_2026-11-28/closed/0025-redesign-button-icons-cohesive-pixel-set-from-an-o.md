# #25 — Redesign button icons (cohesive pixel set from an open-source reference)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/25

## Description

## Redesign the button icons — they read as crude at button size

The shared console's button icons are drawn **procedurally** in `Workstation._glyph(kind, rect, c)` (`runtime/console.py`, ~line 1392) from the indexed primitives (`pix`/`line`/`rect`/`rectb`/`circ`/`circb`) into small ~14–16 px boxes. The vocabulary today: `run, save, close, edit, paint, home, minus, plus, turtle, rabbit, star, dot, get, put, heart`. They're consumed by `_icon_btn` (desktop **EDIT/CODE/PAINT/HOME**, cards **RUN/CODE/CLOSE**, the `-`/`+` steppers, paint **GET/PUT**) and `_draw_icon` (the code-editor top bar). Unknown `kind` draws nothing, so every caller keeps a text label as the guaranteed fallback.

The problem: hand-rolled line/rect/circ shapes at this tiny size look crude and inconsistent — several are barely legible (the brush, pencil, save-tray arrow, turtle/rabbit gauge ends). These icons carry meaning for **pre-literate kids**, so legibility is a feature, not polish.

### Proposal

Replace the procedural shapes with hand-tuned **1-bit pixel bitmaps** designed as a cohesive set:

- Store each glyph as a compact recolorable mask (e.g. a 12×12 or 16×16 bitmask packed as ints / a bytes blob / hex string), blitted on the indexed canvas in the requested color `c` via `pix`/`rect`.
- **Keep the exact `_glyph(kind, rect, c)` signature and the unknown→draw-nothing fallback contract** so callers, the colored backings (`_draw_icon`/`_icon_btn`), and the text fallbacks are untouched. This is an internal swap of *how* a glyph is drawn.
- 1-bit + recolor so each button keeps its accent color (run=green-on, close=white-on-red, etc.).

### Use an open-source reference

Trace/adapt an existing, **permissively licensed pixel icon set** at our sizes rather than free-handing:
- **Pixelarticons** (MIT) — purpose-built pixel icons, closest match to the aesthetic.
- **Kenney** game/UI icon packs (CC0) — no attribution burden.
- Or rasterize a line set (Lucide / Feather / Bootstrap Icons, MIT) down to the grid and clean up by hand.

License must be MIT/CC0/permissive; keep attribution where required (a `NOTICE`/comment). The adapted bitmaps live **in-repo as source** — no runtime asset loading on device (must freeze into the firmware modules).

### Constraints (v0.4 portability contract)

- **host == device**: only the shared indexed canvas primitives; the same `_glyph` backs `runtime/console.py` on host and the frozen `console` module on device.
- **MicroPython-safe**: precompute masks at import, no per-frame allocation storms, modest memory.
- Crisp at **native button size** (code-editor top bar boxes are 16×14; desktop/cards buttons ~14–16 px) — design on that grid, don't downscale a big icon at draw time.

### Acceptance

- Every existing `kind` redrawn from one cohesive set, clearly legible at native size on **both** host (`tools/simulate_desktop.py`) and device.
- `_glyph` signature + unknown→nothing fallback unchanged; existing callers/labels untouched.
- Tests stay green; device memory/CPU impact acceptable (freezes cleanly).

Related: #15 (introduced the icon vocabulary / pre-literate UI), #3 (code editor), #24 (editor visuals).

## Comments (2)

### nikola-j — 2026-06-26

**Implemented + on master.** Procedural button glyphs replaced with a cohesive 12×12 1-bit pixel icon set (adapted from Pixelarticons, MIT), same `_glyph` signature + text fallback. Host-rendered + visually reviewed.

_Status by the autonomous build loop — left OPEN intentionally; close only after on-device testing._

### nikola-j — 2026-06-26

✅ **Shipped + verified** — the cohesive 1-bit pixel icon set is in; the **CODE editor icons read great** (owner). The follow-up — the **edit / paint / map / blocks** glyphs are "kind of meh," consider **color** — is a design refinement folded into the UI/shell overhaul **#46** (it overlaps the broader toolbar/dock rework). Closing the icon-set replacement; color/redesign tracked in #46.
