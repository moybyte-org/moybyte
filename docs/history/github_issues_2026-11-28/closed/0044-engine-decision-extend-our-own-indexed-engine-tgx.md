# #44 — Engine decision: extend our own indexed engine (TGX/PixelRoot32 evaluated + declined)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-06-29
- **Closed:** 2026-06-29
- **URL:** https://github.com/moybyte-org/moybyte/issues/44

## Description

## Engine decision: extend our own indexed engine (don't adopt a turnkey one)

After evaluating the field (research in #43), **no off-the-shelf engine fits our specific combination**: indexed pixel-art + **MicroPython-scripted carts calling our draw API** + host==device sim + ST7789/RGB565 + ESP32-S3 + *composable* (not a framework). Every candidate fails ≥2 of those:

| Engine | Verdict |
|---|---|
| **[TGX](https://github.com/vindar/tgx)** | Gorgeous + fast (30k tris/s on S3), but **RGB true-color (not indexed)**, **mesh-3D (not voxels)**, **AA/bilinear (anti-pixel-art)**, **LGPL-2.1**. Great library, wrong console. **Declined.** |
| **[PixelRoot32](https://github.com/PixelRoot32-Game-Engine/PixelRoot32-Game-Engine)** | MIT + **indexed (PICO-8/NES palettes)** + **SDL2 desktop sim** (great fits!), but **imposes a C++ Scene/Entity/Actor framework that owns the loop** (incompatible with our Python-cart model — we'd "bolt kids onto a C++ entity framework"), **single-author / 22★ low-adoption** (foundation risk), **unclear RGB-TFT path** (mentions mono-OLED/u8g2), **S3 unproven**. **Declined.** |
| **[LovyanGFX](https://github.com/lovyan03/LovyanGFX)** | RGB & 2D-only, **but** composable, battle-tested (M5Stack-grade), best DMA flush on the S3. **Adopt for the flush only** (see below). |
| **Our `kc_gfx` + `kc_compositor`** | Indexed, MicroPython-integrated, host==device, **proven on the S3** — just basic. **This is the foundation.** |

### Decision
**Keep + extend our own indexed engine.** It's the only thing that matches our model, we control it, it's MIT-clean, and it's incremental (not a rewrite). Borrow the proven *techniques* from the research; adopt foreign *code* only where it's contained and low-risk.

### Work plan (all optimization — fits the feature-freeze)
1. **UI snappiness — redraw-on-change + dirty-rect.** The core-value win ("no kid wants a slow computer"): stop redrawing/flushing a static screen every frame; redraw on change, flush only the dirty region (the compositor already has a `DirtyTracker` + `flush_dirty` — half-built). Idle UI → ~0 cost; interaction → instant. ← **first**
2. **Sprite-batch (#43)** — submit N sprites in one MP→C call (the `map()` #32 trick for sprites); kills the effect-dips, helps every sprite game.
3. **LovyanGFX as the DMA flush backend** — our compositor already outputs RGB565; LovyanGFX consumes RGB565 → a contained swap that replaces the hand-rolled banded flush (the one we fought in #40) with a battle-tested DMA path. Robustness + perf, no framework lock-in.
4. **Custom voxel renderer (3D)** — Voxatron-model (indexed voxel volume, fixed-ish camera, column-DDA/splatting), since no engine provides indexed-voxel anyway. Tiered: voxel editor + bake-to-2D-sprite first, scaled live voxel mode later. Stretch.

### Why this is right
Matches our identity (indexed pixel-art + Python carts), keeps full control + MIT, preserves host==device, is incremental, and the research *confirmed* the alternatives don't fit. We just proved our engine runs on the S3 (#40) — now we sharpen it.

Related: #43 (draw-call/perf research + the engine matrix), #40 (flush/memory — LovyanGFX targets this), #33 (SPI clock — done), #6 (runtime — the FPS-vs-authoring tradeoff), #12 (P4 hardware).

## Comments (5)

### nikola-j — 2026-06-26

## Added lever: DMA double-buffering / flush-overlap (+ corrected 60 fps analysis)

**Correction to the earlier "flush is a hard 15 ms wall" framing — it's too absolute.** The ~15 ms full-frame SPI flush is real, but with **async DMA it's *hideable*** — the CPU sets up the transfer and is then free while the GDMA+SPI pushes pixels in the background. So you render frame N+1 **into a second buffer while frame N is still flushing**, and frame time becomes **`max(render, flush)`**, not `render + flush`.

This is the main trick the reference engines lean on (TGX's headline tris/sec is *render* throughput, not panel FPS; PixelRoot32 leans on dirty-regions; both assume a DMA-overlapped flush).

### What it changes
- Today we **serialize**: render (~50 ms) → flush (~15 ms) = ~65 ms → ~15 fps.
- With overlap: `max(50, 15)` ≈ 50 ms → ~20 fps (flush hides for free).
- **If render ≤ ~16 ms → flush-bound at ~60 fps.** So 60 fps full-redraw is *reachable* — it becomes purely a **render-speed** problem (needs ~3× via native-core + sprite-batch + dropping the per-frame `_frame[:] = _fb` copy).

### We already have most of the pieces
The compositor has **two buffers** (`_fb` draw target + `_frame` flush buffer) and the flush is **already async DMA** (`tx_color`, queue-depth 10) — we just currently **wait** on it instead of rendering the next frame during it. So flush-overlap is an achievable rework of the compositor loop (don't block on the in-flight DMA; render into the free buffer; swap), pairing naturally with the LovyanGFX flush step.

### Honest 60 fps verdict (written down)
- **UI / mostly-static screens → instant** (dirty-rect; tiny flushes). ✓ core value.
- **Dirty-rect-friendly games (small moving regions) → 60.** ✓
- **Simple full-redraw games → 60 reachable** via DMA-overlap + a native render ≤16 ms.
- **Heavy full-screen action → ~30** (render too expensive to fit 16 ms on the S3).
- True 60 fps for *everything* is a resolution / interlace / **P4 hardware (#12)** decision, not software alone.

### Updated work plan
1. UI snappiness — redraw-on-change + dirty-rect *(in progress)*
2. Sprite-batch (#43) — cut MP→C draw-call dispatch
3. **DMA double-buffering / flush-overlap** — render frame N+1 during frame N's DMA flush (hide the ~15 ms); pairs with →
4. LovyanGFX as the flush backend — battle-tested async DMA path
5. Custom voxel renderer (3D, Voxatron-model) — stretch

### nikola-j — 2026-06-26

## Step 1 — redraw-on-change — landed on master (`40786c0`)

The console UI now **only repaints + flushes when something actually changed**. A static screen (launcher with a still wallpaper, code editor, menus) costs ~0 — the panel/host window retains the last frame. On device this *also* skips the SPI flush on idle frames (snappier + less power); the big device win without touching the flush path we fought in #40.

### The dirty model (all in shared `runtime/console.py` → host == device)
`frame(dt)` returns early unless `_needs_redraw(dt)`:
- **`_dirty`** — set on a button *press edge* / typed key, a caret move, and every screen/menu switch (`open_settings`/`go_home`/`set_menu_view`/`_leave_menu`/`_start`). Only the press edge (not release/hold) → a press draws exactly one frame then goes static.
- **`_animating`** — a running cart, a live wallpaper backdrop, or the achievement toast / Konami confetti / egg popup. These redraw every frame, exactly as before.
- **pointer snapshot** — `(x,y,visible,down,click)` change catches cursor move, auto-hide, tap, drag.

### Verification
- New `tests/test_redraw_on_change.py` (9): static editor/launcher draw **0 of ~120 idle frames**; one press / one keypress each draw **exactly 1** then static; a running cart draws **60/60**; live wallpaper keeps animating; nav/selection/screen-switch still change pixels (never stale); a crashed-cart error panel is static yet its buttons still redraw on tap.
- **Full suite: 410 passed** (401 prior + 9), incl. the web-console pixel cross-check + the MicroPython spike (greps the frozen `console.py`).

### Bonus
The web console (#22) now sends an empty `cmds` list on a skipped frame (browser retains last frame) — a free wire-traffic win.

### Deferred to step 2 (as the issue allows)
True **dirty-*rect*** flush (flush only the changed region) needs each draw method rewritten to render incrementally — every path currently full-clears (`cls`). The redraw-*skip* already delivers the idle win; incremental-region flush folds into the sprite-batch / compositor work. Device stays on the proven full flush.

### How to test
- **Host:** `python tools/simulate_desktop.py --scale 3` → sit on the launcher / a code editor doing nothing; it should feel calm (and CPU drops). Press a key / move the cursor → instant repaint. Open a game → animates at full rate as before.
- **Device (needs a reflash — not yet built):** idle UI should stop flushing (snappier, cooler); games unchanged. Flag for the next firmware build.

Work plan status: **1 ✓** → 2. sprite-batch (#43) → 3. DMA double-buffering/flush-overlap → 4. LovyanGFX flush → 5. voxel.

### nikola-j — 2026-06-27

## Goal set: 60fps on the current hardware (S3) — the forced architecture

Owner set **60fps** as the target on the existing T-Deck (S3). Reasoning backwards from the 16.6ms budget, two conclusions are forced (not opinions):

1. **Low-res internal framebuffer is mandatory.** Full-frame 320×240 RGB565 over SPI @80MHz = 153,600 bytes ≈ **15.4ms just to flush** → a ~65fps flush ceiling, leaving ~1ms for render. So **60fps @ 320×240 is impossible on this bus**, even with perfect DMA overlap. At **160×120 (2× integer upscale)** the flush is **~3.8ms** → ~260fps flush headroom. Low-res is the PICO-8 move and matches the pixel-art identity.

2. **The per-frame interpreter cost is the second wall.** Low-res cuts the *fill* ~4× but not the *Python*. Est. ~30fps after low-res (Python-bound). The `map()`=12fps finding (1 draw call, still 12fps) says the MicroPython per-frame cost — not draw-call count — is the blocker. To get under 16ms you must **avoid per-frame Python iteration**: a **native engine** owns the per-entity/sprite/tilemap/collision loop (kid script sets high-level intent once/frame, same friendly API), and/or **switch the cart VM to Lua** (PICO-8 hits 60fps on far weaker HW with Lua, ~10× faster than MicroPython). **This is what makes #6 (runtime: Lua vs MicroPython) the decision point — the 60fps goal forces it.**

### The 60fps stack (to validate)
1. 160×120 framebuffer + 2× upscale (mandatory).
2. DMA double-buffer to hide the (~4ms) flush; use **both S3 cores** (flush/audio on core 1) — a C engine can, MicroPython's VM is single-core.
3. Native engine primitives (sprite batch / tilemap+sprite PPU / collision) so the script stays tiny — keeps the current Python API.
4. Runtime call (#6): measure tiny-Python-frames + native primitives vs the 16ms budget; if short, **Lua** is the lever.

Research in progress → `docs/perf_60fps_architecture.md` (framebuffer sizes, Lua-vs-MicroPython benchmarks, data-driven-engine pattern, dual-core/DMA, honest "is 60 reachable and for which games"). Relates to #43 (perf), #6 (runtime), #39 (fixed game viewport / low-res), #12 (P4 = the hardware alternative).

### nikola-j — 2026-06-28

**"Extend our own indexed engine" is paying off** — progress (#43, now closed):

- Flush overlapped via PSRAM-direct DMA: ~20ms → ~1ms.
- Native vector primitives (`circ`/`circb`/`line`) added to `kc_gfx` alongside the existing `spr_batch`/`map`; tap_red 16→38fps.
- Carts measured **render/pixel-fill-bound, not interpreter-bound** (logic <3ms), so the engine — not the runtime — is the right place to invest. Battle 12→27, Hop 11→30.

The PixelRoot32-style techniques we evaluated here are exactly the remaining lever, now scoped as **#54** (scroll engine: pre-rendered background + window-copy + sprites — their "independent resolution scaling / static-layer" idea adapted to a wide bg buffer; the `blit_window` primitive already landed). So we keep extending our own indexed engine rather than adopting theirs — confirmed by real device numbers.

### nikola-j — 2026-06-29

Closing — the engine decision is settled and the optimization plan largely landed.

- **Decision:** keep + extend our own indexed `kc_gfx` / `kc_compositor`. TGX and PixelRoot32 were evaluated and declined (wrong color model / framework lock-in); LovyanGFX kept in mind for flush only.
- **Plan items 1–3 done** (via #43, now closed): redraw-on-change gate, native `spr_batch`, and flush-overlap (PSRAM-direct DMA, ~20ms→~1ms). The "LovyanGFX as the flush backend" step was *superseded* by that PSRAM-direct path — not needed.
- **Remaining lever moved to #54** (scroll engine: pre-rendered background + window-copy) — the PixelRoot32-style static-layer technique adapted to our wide buffer.
- The **voxel renderer** (plan item 5) was always a stretch goal — re-file as its own issue if/when wanted.

Engine direction is no longer an open question.
