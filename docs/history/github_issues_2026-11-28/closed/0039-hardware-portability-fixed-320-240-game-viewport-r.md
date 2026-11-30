# #39 — Hardware portability: fixed 320×240 game viewport + responsive native-res system UI (settings-resizable font)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-07-08
- **Closed:** 2026-07-08
- **URL:** https://github.com/moybyte-org/moybyte/issues/39

## Description

## Hardware portability: fixed game viewport + responsive native-res system UI (settings-resizable font)

**Decision (owner):** the *game* is a **fixed 320×240 indexed canvas** — the console spec, like a fantasy console — scaled fixed-aspect onto whatever panel. The *system UI* (desktop + editors) renders at the **panel's native resolution** and reflows to use the space. Two rendering domains:

| | **Game** | **System UI** (desktop, code/sprite/map/bg editors) |
|---|---|---|
| Resolution | fixed **320×240**, fixed aspect | the panel's **native** size, responsive |
| On screen | scaled, letterboxed **viewport** | fills the panel, reflows |
| Portability | the spec — **carts + the cart API never change** | chrome only; never touches `.kcart` |
| T-Deck (320×240) | fills screen | == game size → **identical to today** |
| 7" panel (#12) | crisp ×N viewport, centered/docked | roomy editors |

**Font is resizable in Settings** (owner ask): a user-adjustable system-UI font / UI scale, persisted in `system.json` (the store from #28), defaulting by panel. It's accessibility *and* density. The game keeps its own 8×8 pixels regardless.

### Why now (not just future hardware)
The **host sim and the web console (#22) already render at arbitrary sizes** — so the moment the system UI is resolution-parametric, you develop carts on the PC / in the browser in a *spacious* editor with the game in a fixed 320×240 preview. The 7" P4 (#12) inherits it. Near-term dev win, hardware-ready later.

### What it requires (and doesn't)
- ✅ **Carts + cart API: zero change.** The 320×240 game canvas is untouched.
- 🔧 **System UI becomes responsive** — the desktop (#28) + editors are currently hand-placed in absolute 320×240 coords (they reference `canvas.w/h` zero times). They must derive layout from the **system-canvas size + the font scale**.
- 🔤 **A scalable system font** — petme128 nearest-neighbor ×1/×2/×3, driven by the Settings scale, so the big screen shows *more content at a readable size*.
- 🪟 **A two-domain seam** — separate "the cart's fixed 320×240 surface" from "the system canvas (panel size)"; composite the game as a fixed-aspect viewport.

### Staging
1. **Seam + settings-resizable font + responsive desktop** — system canvas ≠ 320×240; scalable system font with a Settings control (persisted); the desktop (#28) reflows; the game/editors show in a fixed 320×240 viewport. **Prove on the host sim at a big window + the web console.** ← first step.
2. Make each **editor responsive** (code → sprite → map/bg), one at a time, host/web-verified.
3. **P4 port (#12)** = pick a default UI scale; the per-panel scaler (logical 320×240 → native, integer + letterbox) lands in its compositor.

### Acceptance (per step, host-verifiable)
- The host sim opens at a large window: roomy responsive desktop, a working **Settings → font size** control that persists across reboot, and a running cart shown in a centered fixed-aspect 320×240 viewport.
- On a 320×240 system canvas everything is pixel-identical to today (graceful degradation).
- Carts + the cart API unchanged; portability parity tests still green.

Related: #28 (desktop — becomes responsive), #12 (P4 7" hardware — downstream beneficiary), #22 (web console — immediate beneficiary), #30 (editors), #37 (map editor), #16. Foundational architecture for multi-panel hardware.

## Comments (3)

### nikola-j — 2026-06-26

**Step 1 landed + on master.** Two-domain seam: a `SystemCanvas` (panel size + `font_scale`) for the desktop/chrome, a fixed 320×240 game canvas composited as a centered fixed-aspect viewport (black bezel). **Settings → FONT SIZE** (1×/2×/3×, persisted in system.json). Responsive desktop (icon grid reflows columns/rows, strip/dock/buttons scale). **Byte-identical on 320×240** (T-Deck path unchanged; device effective font scale stays 1). `python tools/simulate_desktop.py --size 960x600 --font-scale 2` (same flags on the web console). 382 tests; agent self-reviewed + fixed 3 bugs. **Step 2 = responsive editors** (code/sprite/map currently a 320×240 viewport).

### nikola-j — 2026-07-08

**Step 2/3 complete (2026-07-08, on the working tree — commit pending):** every Editor tab is now system-domain responsive. Paint, Map, Music and Cards/Config joined Code and Blocks, each with its own `_base`-verbatim layout class (`PaintLayout`/`MapLayout`/`MusicLayout`/`CardsLayout`) so 320×240/1× stays byte-identical (pinned by `tests/test_responsive_editors.py`) while a big panel gets genuinely more content: the paint grid grows to fill (multiples of 48px so 1×1/2×2/3×3 sprites keep whole pixels), the map view shows whole shipped maps at a recomputed fit-zoom with extra palette rows, the tracker gains rows, the cards fill the width. The frozen-cart menu backdrop is gone (every tab always fully covered it) and only a RUNNING cart still draws on the fixed 320×240 game canvas.

Also landed under this issue's umbrella: `Wallpaper.draw` now composites/fills the SYSTEM canvas (cover-crop full-bleed on big panels — previously the fill went to the game canvas and big desktops showed stale pixels), scaled text ships/renders properly through cached strips and the web wire, and the Editor tab-ladder stride now scales with the font (it overlapped at 2×).

With step 1 (seam + font + desktop) long shipped, the acceptance list here reads fully met — suggest closing once the tree lands on master. The per-panel default scale item is #58's.

### nikola-j — 2026-07-08

Landed on master (8687205): step 1 (seam + settings font + responsive desktop) and steps 2/3 (all six Editor tabs system-domain responsive, byte-identical at 320x240) are complete, host-verified at 960x600/1024x600 and over the web console, with the game as a fixed-320x240 composite throughout. The per-panel default UI scale on real hardware rides #58's port.
