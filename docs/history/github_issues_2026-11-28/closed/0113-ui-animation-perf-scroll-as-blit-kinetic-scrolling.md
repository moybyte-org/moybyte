# #113 — UI animation perf: scroll-as-blit + kinetic scrolling (10x cheaper animated frames)

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:wm, area:launcher, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-22
- **Updated:** 2026-10-23
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/113

## Description

> ## STATUS (2026-07-22, host-shipped — see comments for details/numbers)
>
> - ✅ **Phases 0–4 + 6 SHIPPED** (host + web): `scroll_rect` + the `ScrollRegion` paint ring + the shelf/picker blit pilots, kinetic fling (deterministic injected-dt physics, catch-to-stop), the web `scr` op, ship-once covers + static-wallpaper composite (`/assets` imgref), and the windowed-web drag path (32.6ms/237KB → 0.9ms/4.6KB per frame).
> - ✅ **Bonus fixes found by the parity/payload work:** the page's `im`/`imr` clip bug (edge-card covers bled outside the panel — pre-existing, web-only), and a REAL WM bug: gesture-vs-window checks compared the registry key to `win.kind`, so the shared "make" group's drag content-freeze/stamp-defer never engaged on ANY backend (now identity-resolved).
> - ✅ **Phase 7 ON GLASS** (status corrected 2026-08-02 — the bullet below stood unchanged for weeks after the fact): the `moy_gfx.scroll_rect` kernel + `DeviceCanvas.scroll_rect` + the layer `RETAINED_FRAMES = 1` pin were built and flashed to **both boards** some time ago, and the **P4 scrolls smoothly** (owner). The "no C builds on the dev box" caveat that froze this line is no longer true. Still unrecorded: the T-Deck's own numbers, and the on-glass checklist in the comments was never ticked off item by item — so treat this as *shipped and working*, not *measured*.
> - ⬜ **Phase 5 open:** rollout to cards/Files/code editor; Settings first needs its pixel-smooth conversion (it row-snaps today). Windowed-web WINDOW-CONTENT scrolling (RecordingLayer `scr`) also open.

## Gripe

UI animation is the console's weakest feel: scrolling (Library shelf, Settings rows, picker cards, Files grid, code editor) and window moves all read as slow, and there is no kinetic scrolling at all. Drags got their dedicated levers (#58: dirty-union + body-subtract + stamp-defer → 30fps locked); **scrolling never did** — every scroll step today is offset → dirty → a full Python `draw()` of the visible content. On the P4 the measured bottleneck is **per-draw-call dispatch** (the #58 elimination A/B), so re-issuing hundreds of verbs per scroll frame is exactly the wrong loop to run at 60Hz. On the S3 the same redraw is compute-bound (#77) — fewer pixels drawn wins there too.

The display caps at 60Hz, so the "10x" here is **10x cheaper animated frames** (scroll step ~full-redraw-cost → a small blit + a strip) plus kinetic physics — that combination is what reads as "snappy".

**Scope:** UI/chrome scrolling + fling. NOT the cart-world scroll engine — that's #54 (`make_layer`/`draw_layer`, shipped for games). Related: #58 (P4 drag levers + the render-overlap follow-up), #66 (perf ledger), #77 (native-gap analysis), #73 (WM).

## The model

On a scroll step of `d` pixels, don't redraw the content:

1. **Blit** the already-correct pixels of the scroll view shifted by `d` (a within-view rect copy — small, nothing like the 26ms full-screen case).
2. **Repaint only the exposed band** (`|d|` pixels tall/wide): the layer runs its normal draw culled to items intersecting the band. Layers already know their row/card geometry, so this is a handful of dispatches instead of hundreds.
3. Fall back to a full redraw whenever the blit can't engage (first paint, `|d| >=` view extent, content changed, canvas has no blit support).

Scroll cost becomes content-independent and tiny, which is what makes a fling (~60 animated frames/s for ~a second) affordable at all.

## Design

### 1. Canvas primitive: `scroll_rect(rx, ry, rw, rh, dx, dy)`

A **system-canvas** verb (probe + fallback, like `blit_strip_rect` — NOT a cart verb, no v0.4 contract change):

- **Host `runtime/canvas.py`:** pure-Python row-slice move over the index buffer. Direction-aware (memmove semantics: iterate rows bottom-up when `dy>0`).
- **Device (`moy_gfx`):** one small kernel, two modes:
  - *in-place* (src == dst buffer): row-wise `memmove`, direction-aware. This is the S3 framebuffer and every `win.buf` case.
  - *cross-buffer* (src != dst): a shifted rect copy — needed because **the P4 root canvas is a ping-pong pair** (`num_fbs=2`): an in-place blit on a fullscreen P4 surface would read the *other* frame's stale pixels. The correct source is the previously-presented buffer — same shape as the existing `copy`/`blit_window` kernels, so this may be a thin wrapper rather than new C. (This is the trap that would otherwise eat a glass session — the `_BackdropLayer` "both physical buffers" rule, applied to scrolling.)
- **Web `RecordingLayer`:** phase 6 adds a recorded `scr` op executed client-side (canvas self-`drawImage`); until then the probe fails and the web path keeps full redraws (correct, just not faster).
- Constraint: **no C is compiled on the dev box** — the kernel is written/reviewed here, built and validated on CI/glass only. Everything else in this plan is pure Python and fully host-testable.

### 2. `ui.ScrollRegion` grows the blit protocol

`ScrollRegion` is already the one scroll model (offset/clamp/drag; Settings rows + Library shelf + more). It gains:

- `last_painted` offset tracking + an `invalidate()` hook (any content change forces the next paint full).
- `paint_plan(cv)` → either `("full",)` or `("band", band_rect)` — when the delta is blit-eligible it issues `cv.scroll_rect(...)` itself and returns the exposed band. The **layer contract**: draw items intersecting the returned rect only (background fill included), pixels must be identical to a full redraw.
- The scrollbar redraws every frame regardless (it's cheap and always moves).

### 3. Kinetic scrolling (in `ScrollRegion`, so every surface inherits it)

- `drag_move` keeps a short tape of `(t_ms, pos)` samples; **timestamps are injected** (the console loop's ms), never read from a clock inside the region — this keeps the physics 100% deterministic under test (see the wall-clock-flake rule below).
- `drag_end` computes release velocity from the last ~100ms of tape; below a threshold it's a plain tap/stop (must not fight the existing DragTap slop disambiguation).
- `tick(dt_ms)`: `offset += v*dt; v *= friction^dt`; hard stop at the clamp edges (no overshoot/rubber-band in v1 — keep it simple), stop when `|v|` drops under a floor.
- `animating` property → the owning layer marks `ws._dirty` every frame while a fling runs, so the redraw gate treats the fling as animation. Each fling frame is then a blit + band, i.e. cheap by construction (phase order matters: kinetic without scroll-blit would be a slideshow).

### 4. Surfaces (rollout order)

1. **Library shelf / launcher grid** (`launcher_layer`) — the flagship gripe surface, already on `ScrollRegion`.
2. **Settings rows** (`settings_layer`) — already on `ScrollRegion`.
3. Picker/cards (`cards_layer`), **Files grid** (`file_widgets.FileGridView`).
4. **Code editor** (`editors_code`) — row-based: vertical scroll blits whole glyph rows, band = revealed rows; horizontal pan same on the column axis.
5. Sheets / Writer / block editor as follow-ups (same pattern, diminishing urgency).

Every surface keeps the full-redraw fallback forever — it's the correctness reference and the web/degenerate path.

## Phases

- **Phase 0 — baseline (host, proxy metric):** a counting wrapper canvas records draw-verb dispatches + pixels touched per scroll step for each surface. Record the numbers here. No wall-clock anywhere.
- **Phase 1 — `scroll_rect`:** host implementation + tests (overlap direction, clamps, parity vs naive copy); the `moy_gfx` kernel written for CI/glass.
- **Phase 2 — `ScrollRegion` blit protocol** (`paint_plan`/`invalidate`), no consumer yet.
- **Phase 3 — pilot:** launcher shelf + Settings rows on the band contract. Pixel-parity goldens + dispatch-budget assertions.
- **Phase 4 — kinetic** in `ScrollRegion` + redraw-gate wiring. Deterministic physics tests. Ships to all converted surfaces at once.
- **Phase 5 — rollout** to cards / Files / code editor.
- **Phase 6 — web `scr` op** (protocol + client JS + recording-layer support) so the win is visible on the web view too, then restart the hosted webview services.
- **Phase 7 — glass A/B (P4 + S3):** perf_capture scroll-step ms + fling fps, before/after per surface; verdicts land in #66 (ledger) / #58 (P4). Per-board verdicts don't transfer — measure both.

## Host testing (the dev box is weak — this shapes the whole strategy)

1. **No wall-clock performance assertions, ever** (the box is slow and timing tests already flake here). The host proxy for "faster" is the **dispatch count**: a counting canvas asserts a scroll step issues ≤ N verbs (band path) vs the recorded full-redraw baseline. Dispatch count is hardware-independent and directly models the P4's measured bottleneck, and it can't flake.
2. **Pixel-parity goldens:** run the same scripted scroll sequence twice — blit+band path vs forced full-redraw — and assert the canvases are byte-identical, per surface, at 320×240 and one windowed size. A few frames each; cheap even here.
3. **Kinetic physics:** pure-function tests over synthetic `(t, pos)` event tapes with fixed dt → exact offset trajectories. Covers: fling decays to rest, clamp mid-fling, touch-down cancels a fling, sub-threshold flick stays a tap, slop interaction.
4. **Device wiring:** grep-style tests (the `test_micropython_spike.py` pattern) that the frozen sources carry the new verb + region protocol; the C kernel itself is CI/hardware-validated only.
5. **Eyeball:** the hosted web console (`:80`/`:8080`, restart both services after changes). Kinetic *behavior* is visible there immediately; the *speed* win shows once phase 6 lands.

## Non-goals

- No native compositor rewrite (the WM walk is already thin: retained buffers, native stamps, memoized stack).
- Nothing that touches the full screen during an animated frame (26ms PSRAM floor on the P4 — can never fit 16ms).
- No PPA for the scroll blit (1:1 copies measured CPU≈PPA on the P4); `copy_async` overlap is an optional later lever, not core.
- Window-drag speed itself is out of scope here — that's #58's render-overlap (triple-FB) follow-up, which also gives these cheap scroll frames a 60Hz pipeline.

## Comments (11)

### nikola-j — 2026-07-22

## Phases 0–3 implemented (host): `scroll_rect` + the `ScrollRegion` ring + the shelf/picker pilots

All host-side, working tree; 1635 tests pass (12 new in `tests/test_scroll_blit.py`).

**What landed**

- **`Canvas.scroll_rect(rx, ry, rw, rh, dx, dy)`** (`runtime/canvas.py`): in-place rect shift, overlap-safe (direction-aware rows; bytearray slice reads copy), clamped, ignores camera/clip/pal — the `blit_strip` system-verb conventions. Exposed pixels keep stale content; the caller repaints the band.
- **`ScrollRegion` paint ring** (`runtime/ui.py`): `note_painted(frame_no, key, stamp)` / `blit_shift(cv, frame_no, key)` / `invalidate()`. `blit_shift` only fires when the **target framebuffer** provably holds this view's pixels: canvas declares `RETAINED_FRAMES` + `scroll_rect`, the last `RETAINED_FRAMES` paints are consecutive console frames (a gap means another surface may own those buffers), and the buffer's paint shares the caller's `key`. On ping-pong (`RETAINED_FRAMES=2`) the delta is measured against the paint **two frames back** — the same stale-by-2 rule the shelf's streak machinery already encodes.
- **Pilots**: the Library shelf (`LauncherHomeLayer._try_drag_partial` grew the blit tier above the existing #58/#66 band repaint, which stays the fallback) and the Editor project picker (`EditorPickerLayer` got the full streak/statics/partial machinery, previously home-only). Shared `Launcher.draw_shift` draws only cards intersecting the exposed strip + damage rects.
- **Keys pin everything the pixels depend on**: `sel` (focus ring), the statics key, and a new `ws._cover_gen` (bumped in `_cover_finish` + the re-scan clear) so a cover thumb landing mid-drag forces a full band repaint instead of pinning stale fallback art. The **cursor stamp** is recorded per paint and returned by `blit_shift`; the blit frame damages both its old and shifted rects.

**A rule learned the empirical way** (the picker's dot grid caught it): **everything inside a scrolled band must be a pure function of the offset.** The picker's screen-anchored backdrop dots shifted off-lattice in the card gaps (pixel diff in the parity golden). Fix: in-band dots now ride the scroll (`-(scroll % step)` lattice), static outside the band; at rest (scroll 0) byte-identical to before. Phase-5 surfaces must apply the same test to their backdrops.

**Phase 0/3 numbers** (host proxy = draw-verb dispatches per drag frame, 14 carts, 9px/frame drag; flake-free, no wall clock):

| surface | #113 blit frame | pre-#113 band repaint | full screen redraw |
|---|---|---|---|
| home shelf | **161** | 301 | 350 |
| picker | **161** | 385 | 428 |

The blit frame's count scales only with the exposed strip (identical on both surfaces), not with visible content — on glass the gap widens: the band path re-blits every visible cover through `moy_gfx` per frame, the blit path is one native shift + ≤2 cards. Typical touch deltas (3–5px/frame) expose 0–1 cards, so most real drag frames sit well below 161.

**Verified**: pixel-parity goldens (blit vs forced-full, both surfaces, byte-identical below the bar), `scroll_rect` vs naive reference in all directions + clamps, ring eligibility rules (capability/gap/key/extent, ping-pong delta), fewer-cards budget assertion. Webview services restarted (behavior there unchanged — `RecordingLayer` has no `scroll_rect`, so the web path keeps full frames until Phase 6).

**Next**: Phase 4 (kinetic in `ScrollRegion` — the substrate now exists: injected frame numbers, deterministic by construction), Phase 5 rollout (note: Settings scrolls by whole-row snapping today, so its pixel-smooth conversion belongs with kinetic, not the parity-preserving band work), Phase 6 web `scr` op, Phase 7 glass A/B (device `DeviceCanvas.scroll_rect` C twin — CI/hardware only, not built on this box; win.buf canvases on the P4 should declare `RETAINED_FRAMES = 1` to engage in windows).

### nikola-j — 2026-07-22

## Phase 4 (kinetic) + Phase 6 (web `scr`) + the device kernel — implemented; device part ⚠️ NEEDS ON-GLASS TESTING

1650 tests pass (12 new kinetic, 3 new web, 1 firmware wiring grep). Webview services restarted — **kinetic fling + blit frames are live on both hosted ports now.**

### Phase 4 — kinetic scrolling (shipped, host-verified)

- Physics lives in `ui.ScrollRegion` (constants `FRICTION=0.995`/ms, `MIN_FLING=0.15` px/ms, `STOP_VEL=0.02` px/ms, `VEL_EMA=0.5`): release velocity is an EMA over per-frame finger deltas measured in `drag_move(p, dt_ms)`; `tick(dt_ms)` integrates the coast with per-ms friction and hard-stops at the clamp edges (no overshoot in v1). **Every dt is injected** (`ws._frame_dt_ms`, clamped at 100ms) — no clock is ever read, so trajectories are deterministic under test.
- The input phase routes every frame even when draws are gated, so a held-still finger decays the EMA — hold-then-release is a stop, not a fling. A touch mid-coast **catches** the shelf (`drag_start` → `stop()`), and `DragTap` swallows that catch's release so it can never launch a cart.
- Fling frames keep the redraw gate open via `Workstation.request_frame()` (the `_covers_deferred` re-arm pattern — a `mark_dirty()` during a draw would be consumed before the gate reads it), and the drag-partial gates now include `flinging`, so **coasting frames ride the blit path** (verified: ≥3 scr blits over 5 coast frames, and a mid-fling frame is byte-identical to a forced full repaint).
- Both grid pilots (home shelf + picker) inherit it through the shared `Launcher`. A programmatic scroll (arrows/keyboard/`set_items`) cancels a live fling via the `scroll` setter.

### Phase 6 — web `scr` op (shipped, host-verified)

- `DrawRecorder`/`CommandCanvas` record `scroll_rect` as `["scr", rx, ry, rw, rh, dx, dy]`; the page's `rep()` gains a `scr` handler (`copyWithin` rows on the retained index buffer — memmove semantics, the exact `Canvas.scroll_rect` twin); `replay_to_canvas` replays it via the raster `scroll_rect`.
- `CommandCanvas.RETAINED_FRAMES = 1`: the browser's retained buffer holds the last shipped frame, so the console's blit gate engages over the web transport — a drag/fling frame ships one tiny `scr` + the exposed band instead of every card (bandwidth + client raster both drop).
- **Idempotency guard:** a `{"same":1}` surface is *replayed* from the client cache, and re-applying `scr` shifts again — so `SurfaceDelta.encode` never collapses a scr-carrying stream to `same:1` (it still updates the cache, which must mirror the client's `SURF` exactly).
- **Device Tee stays conservative:** `TeeCanvas.RETAINED_FRAMES = 0` pins the blit path OFF while the device web view is bound — the panel ping-pong (2) and the browser (1) disagree on retention, and in stream mode the panel isn't painted at all, so there is no single correct answer. `TeeCanvas.scroll_rect` still records+forwards defensively (an `__getattr__` fallthrough would tear the browser stream). Revisit if the device web view ever wants the blit win.
- Known transient: a client (re)connecting **mid-drag** sees band-only frames until the release full paint (~self-heals in under a second). Same class as the existing reconnect behavior.
- End-to-end proof: identical drags on a raster console and a recording `WebConsole`, every shipped frame replayed — pixels byte-identical below the bar, with real `scr` ops in the stream.

### Device kernel — ⚠️ WRITTEN BLIND, NEEDS ON-GLASS TESTING (both boards)

Per the no-local-C rule, none of this has been compiled or run on hardware yet:

- `native/moy_gfx/modmoy_gfx.c`: `scroll_rect(buf, stride_px, rx, ry, rw, rh, dx, dy)` — in-place per-row `memmove`, vertical order follows dy, clamped; registered in the module table. Staged to BOTH boards (the P4 rides `native/.staged/`).
- `modules/device_canvas.py`: `DeviceCanvas.scroll_rect` (native kernel + a bytearray-slice fallback), and **`new_layer` now pins `lay.RETAINED_FRAMES = 1`** — a layer (incl. a P4 `win.buf`) is ONE persistent buffer; inheriting the root's ping-pong `2` would make `blit_shift` measure deltas against the wrong paint. This is the P4-windowed-surface trap flagged in the plan, closed pre-emptively.
- The ring math already handles the root ping-pong (`RETAINED_FRAMES=2` → delta vs the paint two frames back, consecutive-painted-frames required — the same stale-by-2 rule the home partial's streak encodes).
- Wiring pinned by `tests/test_micropython_spike.py::test_scroll_rect_wired_for_ui_blit_scroll`.

**On-glass checklist (Phase 7):**
1. Build on CI, flash both boards; verify boot + a plain drag (blit engages: no visual tearing on the shelf/picker, S3 fullscreen + P4 fullscreen Library).
2. Verify the P4 ping-pong case specifically: drag slowly (1–3px deltas) and look for one-frame-stale shimmer — that's the failure signature if the ring/buffer alignment is off (fallback: the full band repaint is one gate flip away).
3. Kinetic feel on glass: fling the shelf; tune `FRICTION`/`MIN_FLING` if the coast feels too long/short at device frame rates (constants are per-ms, so they should transfer).
4. Measure scroll-step ms + fling fps via perf_capture, before/after; verdicts land in #66 (S3) / #58 (P4).
5. Device web view: confirm the Tee's pinned-off path (no blit while web view enabled) renders clean.

### Still open

- Phase 5 rollout (Settings needs its pixel-smooth conversion first — it row-snaps today; then cards/Files/code editor).
- Windowed-web window-content scrolling (`RecordingLayer` has no scr — windows keep full redraws; the fullscreen Library already gets the win on :8080).
- Overshoot/rubber-band polish for kinetic (deliberately out of v1).

### nikola-j — 2026-07-22

## Web cover-bleed fixed (pre-existing, exposed by kinetic scrolling)

The owner's on-phone screenshot showed edge-card cover art drawn outside the Library panel on the web view (e.g. a cover floating left of the panel, another bleeding past its right edge). **Web-only and pre-dates #113** — kinetic scrolling just made partially-visible edge cards a constant sight.

**Root cause:** cover art is `_paint`-tagged, so it ships over the wire as the compact paint-image ops (`img`/`imgref`) — and BOTH of that op's non-raster consumers ignored the clip rect (and camera): the page's `im`/`imr` only bounds-checked against the canvas, and `replay_to_canvas` blitted via the canvas-clamped `blit_indices`. The raster `Canvas.spr` clips per-pixel (host correct), and the **device is unaffected** (its paint fast path stamps through `blit565` WITH the clip rect — verified in `device_canvas.py`).

**Fix:** the page's `im`/`imr` now honor camera + clip (clip bounds subsume the old raw canvas checks), and the replayer draws paint images through `canvas.spr` (transparent=-1, the `_CoverImage` contract) so the live camera/clip state applies exactly like the truth path. Regression test: `test_paint_image_replay_honors_the_clip` forces a paint image across both clip edges and asserts replay == raster, byte-for-byte. 1651 tests pass; webview services restarted.

(Owner verdict on Phase 4 meanwhile: kinetic scroll works and looks smooth, even over VPN from another country.)

### nikola-j — 2026-07-22

## Web payload measurements + cover ship-once fix; NEXT WORK ITEM: windowed-web drag path

Owner report: the 1024×600 windowed desktop feels much slower than the 320×240 view (over VPN). Measured (server step ms + JSON payload per painted frame, this box):

| scenario | server ms | payload BEFORE | payload AFTER | blit |
|---|---|---|---|---|
| 320×240 shelf drag | 0.2 | 4.6 KB | **1.4 KB** | ✓ |
| 1024×600 shelf drag | 0.4 | **101.9 KB** | **4.5 KB** | ✓ |
| 1024×600 fling tail | 0.1 | 121 KB | **8.9 KB** | ✓ |
| 1024×600 full home repaint | 1.2 | ~395 KB | **~109 KB** | n/a |
| 1024×600 **window drag** | **32.6** | 237 KB | 237 KB (unchanged) | ✗ |
| idle (both) | ~0 | 0 (gate closed) | 0 | — |

**Diagnosis:** scroll/fling were already on the blit path at 1024×600 — the payload was **cover art shipping inline per redraw**: covers are nameless `_CoverImage`s, so `_paint_cmd` fell back to inline b64 (~40KB per big cover, every frame an edge card redrew) instead of the #63 Fold 4 `imgref`+`/assets` ship-once lane.

**Fix (shipped, both transports):** `_cover_finish` serial-names each cover (`cover:N`, never reused — an edited cover's rebuild gets a fresh name so a browser can never show a stale hit), `Workstation.cover_assets()` exposes the live cache, and both `/assets` builders (host `web_console.assets`, device `device_webview` — the device side rides the same lane so its page keeps rendering covers; **needs the usual on-glass pass**) merge it. A cover built after the page's last fetch misses client-side and latches the existing `imgWant` refetch loop — self-healing. `/assets` one-time cost ~290KB. Crosscheck/replay tests updated to resolve `imgref` covers via assets, exactly like the browser. 1651 pass; webview services restarted.

Shelf drag at 1024×600: **~102 KB → 4.5 KB per frame (~23×)**. Over a VPN this is the difference between ~3 MB/s and ~135 KB/s at 30fps.

**Also learned:** an active achievement toast/confetti legitimately disables the drag-partial path (`ws._animating`) — brief full-frame bursts after an unlock are by design, not a regression.

### NEXT: the windowed-web window-drag path (the remaining desktop tax)

A desk window drag measures **32.6ms server CPU + ~237KB/frame, no fast path**: the web `RecordingLayer` fails the `blit_strip_rect` probe, so `_draw_windows` falls back to full restore + re-record. The retained-layer reference mechanism (`deflayer` ship-once + `blit_layer` by reference) exists — a pure MOVE frame *should* ship as "backdrop layer ref + window layer ref at new x,y + bar" (~1KB), but something re-records/re-ships content per drag frame. To investigate:

1. Why the moving window's `RecordingLayer` stream re-ships per drag frame (content unchanged during a pure move — is `win.buf` re-rendered, or does the deflayer gen churn?).
2. Whether the `_BackdropLayer` cache participates on the web path at all, or the fallback repaints wallpaper + siblings into the root stream each frame.
3. The remaining ~109KB full-home-repaint payload is the **wallpaper composite** shipping as one inline b64 image — same ship-once treatment (name the computed backdrop, invalidate on wallpaper change) would cut full repaints to a few KB. Likely the same mechanism as (1)/(2).

Win condition: a window drag frame ≤ a few KB and ~1ms server-side; the desktop view then feels like the fullscreen one over VPN.

### nikola-j — 2026-07-22

## Windowed-web drag path fixed: 32.6ms/237KB → 0.9ms/4.6KB per frame (~50×) — and a real WM bug found

The payload autopsy of a desk window-drag frame found THREE stacked causes; all fixed, 1652 tests pass, services restarted.

**1. A genuine WM bug — the make group's drag freeze never engaged (affects the P4 too).** Gesture tuples carry the window REGISTRY key (`"make"` for the shared picker/Editor group), but every gesture-vs-window test compared it against `win.kind` — the CONTENT kind (`"picker"`/`"menu"`). They never matched for the group, so during a make-window drag the `_draw_app_window` content-freeze and the P4 stamp-defer silently didn't engage: the picker/Editor content re-rendered (and on the web, re-shipped its whole recorded stream, ~23KB/frame) every drag frame. Same mismatch sat in `_gesture_extent`'s resize-rubber branch and `_blit_backdrop_cache`'s body-subtract (miscomputed damage for make-window RESIZES — a stale-trail risk on glass). All gesture-vs-window comparisons now resolve through `_wins` identity (`self._wins.get(key) is win`). **This should also help P4 make-window drags on glass** — the "editor-tab layout re-run per drag frame" waste the freeze was built to avoid was still happening for exactly the picker/Editor window; re-measure on-glass alongside the scroll_rect pass. Regression-pinned by `test_group_window_drag_freezes_its_content`.

**2. The wallpaper composite shipped ~100KB of inline b64 every desk/drag frame.** The backdrop cover-crop composite is a nameless `_paint` blit. Now: when the composited 320×240 frame is STABLE across draws (any static wallpaper), it gets a serial name (`wall:N`), rides `/assets` once (`Wallpaper.wire_assets`, merged via `cover_assets` on both transports), and each draw records a tiny `["imgref", x, y, name, scale]` — the imgref wire form grew an optional scale element (page + replayer updated; the bare 4-element form stays byte-identical). A LIVE wallpaper's changing frame keeps the inline form (naming a churning frame would refetch the whole asset set per frame).

**3. `_capture_backdrop` retried and failed every drag frame on the web root** (a recording canvas has no pixels to snapshot), leaking one RecordingLayer per frame into the recorder registry and forcing the live desktop redraw. The except path now sets `_backdrop_unsupported`, so the mechanism stops retrying for good on canvases that can't support it (host raster + device keep the cache).

**Measured after (1024×600 windowed, host):**

| scenario | before | after |
|---|---|---|
| window drag | 32.6 ms + 237 KB/frame | **0.9 ms + 4.6 KB/frame** |
| full desk repaint | ~109 KB | **~28 KB** |

A drag frame is now: chrome rects + desk icons + `blit_layer` window reference + one wallpaper `imgref`. Combined with the cover fix, the whole desktop view should now feel close to the fullscreen one over VPN.

**On-glass follow-ups added to the checklist:** the make-window drag/resize freeze fix (should lift P4 drag fps beyond the 30-locked measurement, which unknowingly included the re-render waste) and the resize damage-extent fix (watch for the old stale-trail on make-window resizes being gone).

### nikola-j — 2026-07-25

## Phase 7 on-glass checklist — P4 half done (2026-07-25)

Flashed the P4 with the current tree; full session data in [#58's comment](https://github.com/nikola-j/moybyte/issues/58#issuecomment-5079924190). Against the checklist:

1. ✅ **Build + flash + boot** — clean (P4 only; **T-Deck still pending flash**).
2. ✅ **Kernel correctness**: `moy_gfx.scroll_rect` passes a 12-case byte-exact REPL test vs an as-if-buffered reference (clamps, both axes, overlap, no-ops). The blind-written kernel is right.
3. ⬜ **Visual shimmer check needs eyes**: the slow 1–3px drag / ping-pong stale-frame signature can't be seen over serial — owner pass pending (board is on the desk, ready).
4. ✅ **Make-window drag freeze fix works on glass**: isolated drag 23–26fps with `wmw`≈13ms (content freeze + union + stamp-defer all engaged). It does NOT go past the ~30fps lock — the make window is 896×540, so the DMA fence bounds it; the render-overlap lever is unchanged.
5. ⬜ Resize stale-trail check — eyes pending.

**Repaint-granularity note for Phase 5:** the first picker open at a new size churns ~15–20s at ~4fps because each cover-finish dirties the WHOLE shell (~250ms full make-window repaint × 29 covers while sidecars build; one-time per size, second open ≈2 frames). A per-card partial repaint on cover-finish is the same "repaint only the exposed band" idea this issue owns — noting it here as a Phase 5 candidate.

### nikola-j — 2026-07-25

Owner eyes-on verdict (2026-07-25, P4): **slow-drag shimmer is fine and the make-window resize stale-trail is gone** — Phase 7 checklist items 3 and 5 both pass on glass. Combined with the byte-exact `scroll_rect` kernel test and the drag-freeze measurement in [the earlier comment](https://github.com/nikola-j/moybyte/issues/113#issuecomment-5079926492), the P4 half of Phase 7 is done. **Remaining: the T-Deck flash + the same pass on that board.**

Also from that session, relevant to Phase 5's Settings conversion: Settings' touch scrolling was outright BROKEN on the windowed tier (rows wouldn't move; a release snapped back to the top). Root cause was the per-frame `_clamp_scroll` fighting the drag — fixed, with fullscreen + windowed regression tests. So Phase 5 now starts from a Settings list that at least row-snaps correctly under touch.

### nikola-j — 2026-07-29

T-Deck flashed 2026-07-29 (the Phase 7 half that was pending) -- and the first thing the owner hit on glass was not the blit path but kinetic scrolling itself: *"a bit of lag, or kind of weird behavior, when scrolling the game list"*.

**Root cause, fixed in `714d385`: a device-only phantom release.** `Touch.poll` returned `None` whenever the GT911 had no fresh sample, and `run_desktop` reads "no sample" as "no finger" (`pointer.down`). So mid-drag the console saw a RELEASE: `DragTap.frame` ended the gesture and ran `drag_end`, which under Phase 4 can launch a fling all by itself -- and the rest of the swipe then moved nothing, because a resumed hold carries no new press edge to re-arm the drag. #74 measured the controller clock-stretching 20-45ms on 75-90% of finger-DOWN reads, so at 30-60fps this was roughly every other frame. **The faster the console got, the worse the shelf scrolled**, which is why it read as a recent regression.

Fix: hold the last point while the finger is down (`HOLD_SAMPLE_MS=400` + a missed-release net), exactly what the P4's `p4_input` already does. The repeats are flagged `pointer.fresh=False` and `Workstation._tick_pointer_dt` banks their time for the next real sample -- charging a repeat a zero delta halves the release velocity per stale frame (killing real flicks), and charging one frame's dt to a three-frame finger delta reads 3x too fast. Host tests pin both halves.

**Owner verdict on glass: "drag now works a lot better."** Residual tap latency is the GT911's own stretched read, which this cannot shorten -- #74's recorded next lever (touch read jumps the queue ahead of the kbd read when an INT edge is pending) still stands.

Checklist status: item 1 (build/flash/boot + a plain drag) passes on the T-Deck now. The **slow-drag shimmer check (item 2/3) still needs eyes** on this board, and the perf_capture scroll-step A/B (item 4) has not been taken here -- note that any fps measured on this board right now is against the #172 regression, so scroll numbers should wait for that.

### nikola-j — 2026-09-20

## Phase 5's gating item landed: the Settings rows travel by pixels, and fling (`3a3fcf7`, dev)

Settings was the last list still moving a whole row at a time. The cause was narrower than "it needs a pixel-smooth conversion": `set_top` is a row INDEX and it was the only scroll state, so `_scroll_region` re-snapped the region's offset from it on **every pointer sample**. A drag shorter than one row moved nothing at all, and crossing one jumped.

**The model now.** The region owns the pixel offset and the pushes go one way each: a finger pulls `set_top` from the region (`_rows_pointer`, unchanged), and only the row-minded movers — a d-pad step, a reset, the range clamp when it finds an actual strand — push back through the new `_sync_scroll_from_top`, which also stops a live fling. Rows draw at their slot minus `_scroll_px()`, the sub-row remainder. Visibility became a band intersection rather than a slot range, so the partial row at each edge is drawn and tappable, and the draw clips to `_rows_viewport()` — the same rect the ScrollRegion measures its view by, so the clip and the scroll extent cannot drift — with the chevrons and scrollbar left outside it.

**The fling was a one-line miss.** `ScrollRegion` has carried the physics since Phase 1, and nothing here reached them: `_rows_pointer` called `DragTap.frame` without `dt_ms`, so `drag_move` took the documented legacy path and the release velocity stayed 0 forever. Feeding `ws._pointer_dt_ms` (the channel the launcher already uses) arms it; `rows_anim_frame` advances it at the top of the draw so the painted offset is this frame's; and `_animating` learns `rows_flinging()` so the gate does not close on the release frame and stop the list dead.

**Two existing tests moved with the behaviour**, which is worth recording because both were right when written:

- `test_scroll_position_survives_the_release` pinned the position as *exactly* unchanged after letting go — written when this list had no kinetic scroll. The invariant it defends is that a release never throws the list back to the start (the original on-glass report), so it now pins where the motion comes to **rest**, asserts it never coasts backwards, and then that nothing re-snaps it.
- `test_settings_drag_release_never_clicks_a_row` reset the scroll by assigning `set_top` directly. That no longer clears the fling its own drag now arms, so the next press **caught** that fling instead of activating a row — which is correct catch-to-stop behaviour, not a regression. The reset goes through `sl.reset()`, the real path.

Five new guards in `tests/test_settings_scroll.py`: a sub-row drag moves the rows without crossing a slot, the row below the fold becomes partly visible, a d-pad step re-aligns whatever remainder a finger left, a released fling coasts with no input (and the redraw gate knows), and a fling comes to rest with the slot agreeing with the pixels.

Full suite 5130 green, `tools/preflight.sh` green. Not measured on glass — this is a feel change on a surface whose cost is unchanged, so it wants the owner's thumb, not a sweep.

## What is left in Phase 5, stated accurately

The body's "rollout to cards/Files/code editor" needs one correction: **`scroll_rect` has exactly one call site in the tree** — `launcher_layer.py:354`, via `draw_shift`. The `ScrollRegion` *interaction* model is everywhere (app_shell, Settings, launcher), but scroll-as-blit itself never left the shelf/picker pilots.

That matters because of what `draw_shift`'s own docstring records from P4 glass: at 1024x600 the blit path measured 26.8ms against 31.3ms for the plain full draw — **4.5ms, not an order of magnitude** — because 15.2ms of it is the one `scroll_rect` moving a 874x429 band, and the cards cover 420 of its 429 rows so there is no empty backdrop to skip. The premise holds at 320x240 where the band is 25x smaller. So a blind rollout to the desktop tier is not obviously worth it, and the honest next step is per-surface: **Files/Storybook** (`app_shell.py`) is the cheap one — it still row-snaps and still feeds its `DragTap` no dt, so it has no fling either, and it is the same conversion this commit just made.

### nikola-j — 2026-10-03

Closing. Scroll-as-blit and kinetic scrolling are in:
- `ui.ScrollRegion` fling over the `scroll_rect` blit ring: `DeviceCanvas.scroll_rect` (`device/device_canvas.py`) over the `moy_gfx` kernel, which the host reaches through `runtime/gfx_binding.py` (f34f8b72).
- Settings rows travel by pixels, and a fling coasts them (3a3fcf7d). The launcher scrolls by blit.
- Pinned by `tests/test_kinetic_scroll.py`, `tests/test_scroll_blit.py`, `tests/test_scroll_ring_rotation.py` and `tests/test_settings_scroll.py`. Verified on the P4 on 2026-07-25.

Not done, following the call above that a blanket rollout "is not obviously worth it": the `app_shell.py` lists (Files, Storybook) still snap row by row, and the cards and the code editor were never moved onto `scroll_rect`. The web `scr` op is moot, because the recorder went with the streaming sunset.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-23

## Scroll-as-blit for the verbs engine: what a hardware shift costs on each board (2026-10-23)

These are the measurements behind `docs/scroll_blit_2026-10.md`, the design that brings this issue's shift-and-band to the UI verbs engine's scroll regions (Settings, Files, Get Carts, Storybook, My Art, Calc). Today those regions repaint their whole window on every scroll frame.

**Method.** Two RGB565 buffers in PSRAM (`moy_alloc`) at each panel's stride (Guition P4 1280 px, Waveshare P4 1024 px). Each region shifts by 8 rows, content moving up. Every number is a median of 5 runs, in ms, taken through `tools/board.py <b> py`. The console loop is blocked during a call, but DSI scan-out keeps running.

What each engine is:
- **CPU in place** is `moy_gfx.scroll_rect`. **CPU cross** is `blit565` from the other buffer.
- **PPA** is `moy_ppa.rotate` at angle 0: the SRM engine.
- **GDMA** is the AXI async memcpy, through `moy_ppa.dma_copy` (blocking) and `snap` (async). It moves one contiguous span per transfer, so either the region covers whole buffer rows, or each region row is its own transfer.
- **2D-DMA** is the DMA2D M2M block copy (`esp_async_fbcpy`, in ESP-IDF 5.5.1's `esp_lcd`). It ran through a throwaway probe verb that was flashed once to each P4 and is not committed. Its submit includes the source and destination cache writeback.

### Guition P4 (1280 stride)

| per shift | 1120×600 | 864×400 |
|---|---|---|
| CPU in place (`scroll_rect`) | 35.3 | 18.1 |
| CPU cross-buffer | 30.8 | 15.9 |
| *CPU fill of the same region* | *15.1* | *7.9* |
| *PPA fill of the same region* | *5.3* | *3.5* |
| PPA, blocking: in place / cross | 29.6 / 29.5 | 15.5 / 15.3 |
| PPA, CPU cost of a non-blocking submit | 0.09 | 0.09 |
| GDMA, whole 1280-px rows as one span | 15.3 | 10.2 |
| GDMA async (`snap`): submit / landed | 0.45 / 15.4 | 0.37 / 10.5 |
| GDMA, one transfer per region row | 63.4 | 39.9 |
| **2D-DMA, blocking: cross / in place** | **9.8 / 9.2** | **5.1 / 4.8** |
| **2D-DMA, CPU cost of the submit** | **0.04** | **0.04** |
| 2D-DMA landed, with a CPU band fill beside it | 10.4 | 5.5 |
| band fill (8+48 rows): alone / beside PPA / GDMA / 2D-DMA | 0.28 / 1.75 / 2.52 / 2.18 | 0.23 / 1.36 / 1.96 / 1.67 |
| Python heap walk (~8.9 ms): alone / beside PPA / GDMA / 2D-DMA | 8.91 / 8.91 / 8.85 / 8.92 | 8.92 / 8.90 / 8.94 / 8.91 |

### Waveshare P4 (1024 stride)

| per shift | 960×520 | 864×400 |
|---|---|---|
| CPU in place (`scroll_rect`) | 25.8 | 17.8 |
| CPU cross-buffer | 22.8 | 15.7 |
| *CPU fill of the same region* | *10.3* | *7.3* |
| *PPA fill of the same region* | *4.2* | *3.2* |
| PPA, blocking: in place / cross | 21.6 / 21.2 | 15.2 / 14.9 |
| PPA, CPU cost of a non-blocking submit | 0.09 | 0.08 |
| GDMA, whole 1024-px rows as one span | 10.0 | 7.6 |
| GDMA async (`snap`): submit / landed | 0.38 / 10.2 | 0.33 / 7.7 |
| GDMA, one transfer per region row | 52.9 | 40.1 |
| **2D-DMA, blocking: cross / in place** | **6.5 / 6.7** | **4.7 / 4.6** |
| **2D-DMA, CPU cost of the submit** | **0.04** | **0.04** |
| 2D-DMA landed, with a CPU band fill beside it | 7.2 | 5.1 |
| band fill (8+48 rows): alone / beside PPA / GDMA / 2D-DMA | 0.24 / 1.37 / 1.96 / 1.58 | 0.22 / 1.25 / 1.76 / 1.41 |
| Python heap walk (~8.9 ms): alone / beside PPA / GDMA / 2D-DMA | 8.90 / 8.96 / 8.90 / 8.93 | 8.90 / 8.93 / 8.96 / 8.96 |

### T-Deck and Guition S3 (CPU only, 320×240 desk, root in PSRAM, ring of 2)

| per shift | 320×190, 8 rows | 296×160, 4 rows |
|---|---|---|
| CPU in place (`scroll_rect`), up / down | 6.9 / 6.4 | 5.5 / 5.0 |
| CPU cross-buffer (`blit565`) | 3.4 | 2.8 |
| *CPU fill of the same region* | *2.2* | *1.7* |
| band fill (the exposed rows) | 0.03 | 0.03 |

The two boards measure the same to within 0.01 ms; the table is the T-Deck's.

**Verdict:** no shift on the S3 boards. An in-place shift costs about 3× a fill of the region, and a cross-buffer shift about 1.5×, so the S3 lever is `None`. A shift would only pay where a region's whole raster, not just its ground, measured above about 3.4 ms. Nothing here measured that.

### Correctness

These are byte checks of a row- and column-coded pattern, inside and around the region.
- **CPU `scroll_rect`** is exact in both directions.
- **Every cross-buffer copy** (CPU, PPA, GDMA, 2D-DMA) is exact in both directions.
- **In place, the PPA, the GDMA and the 2D-DMA all copy forward.** Each is exact when the destination sits above the source, which means content moving up (the offset growing). Each is corrupt when the destination sits below. The PPA was checked at shifts of 1, 3, 8, 40 and 200 rows. No same-buffer PPA op hung.

### Verdict

- **A CPU shift loses on both P4s.** It costs 2.3–2.5× a fill of the same region, which confirms the app-drag agent's 34 ms against 15.7 ms.
- **The PPA is off the CPU but slow.** A submit costs 0.09 ms, and the Python beside it is not slowed. But its engine time is CPU-like, about 21–30 ms for a large region, so on a big window the fence would wait.
- **The GDMA only works on whole buffer rows.** It never has them under direct render, where the region sits inside a 1024- or 1280-px framebuffer. One transfer per row costs 40–63 ms.
- **The 2D-DMA wins.** It costs 0.04 ms of CPU to submit. It lands in 4.6–10.4 ms, which is 3× the PPA's speed and faster than a CPU *fill* of the same region. Python running beside it is unaffected, and a CPU band fill beside it slows from about 0.25 to about 2 ms (PSRAM contention). Cross-buffer works in either direction. In place it works only when content moves up.

### What it should buy (a model, measured at the build's gate)

The app-drag agent measured the Guition's scroll frames at Get Carts 47 ms, Storybook 36, Settings 31 and Calc little. About 30–45% of each was a whole-window `mg_fill_run`, and about 35% was Python. On a shift frame the region's raster goes away. In its place come a 0.04 ms submit, a band raster of about 2 ms under contention, and the overlay restore, which is a handful of fade rows. The 2D-DMA's 5–10 ms lands inside the region pass's own Python, so the fence should rarely wait. The expectation is therefore the agent's sketch, Get Carts ~47→~20–25, Storybook ~36→~18–22, Settings ~31→~15–19 and Calc little, with the 2D-DMA standing where it assumed "a DMA". With the PPA instead, a large region's 21–30 ms outlasts the pass and gives about half of that gain.

**A finding beside the design:** a PPA fill of a window-sized region is 2.3–2.8× faster than the CPU's (5.3 vs 15.1 ms at 1120×600). The verbs' page ground draws through the C row's `mg_fill_run` on the CPU, so the frames that still repaint in full do not get it.
