# #54 — Scroll engine: pre-rendered background + window-copy for 60fps any-direction scrollers (Stage 1 plain copy, Stage 2 GDMA-async)

- **State:** CLOSED
- **Labels:** area:perf, area:carts, maturity:prototype, build:device
- **Author:** nikola-j
- **Created:** 2026-06-28
- **Updated:** 2026-08-17
- **Closed:** 2026-08-17
- **URL:** https://github.com/moybyte-org/moybyte/issues/54

## Description

## Goal

Smooth (target **60fps**) **any-direction** scrolling games (Mario-style platformers, top-down adventures) on the T-Deck. Today a scroller re-renders the whole background every frame via `map()` (~12-14ms), so frames are render-bound at ~30fps. The flush is no longer the bottleneck (#43: flush is ~1ms, fully overlapped).

## The model

Don't re-render the background each frame. Pre-render the level (the whole level, or a 2×-screen circular buffer) into a wide RGB565 PSRAM buffer **once**, then each frame:

1. Copy the visible 320×240 window at the camera offset into the framebuffer (`kc_gfx.blit_window` — a flat per-row `memcpy`). The window copy also auto-erases last frame's sprites (fresh bg overwrites them).
2. Draw the actors on top (`spr_batch`).
3. Flush (already ~1ms, overlapped — #43).

This scrolls in **any direction** (just move the window x,y) — unlike ST7789 hardware scroll, which is single-axis. And a flat window copy is far cheaper than `map()`'s per-pixel tile re-render.

## Measured (device, T-Deck S3)

- Window copy, 153KB (320×240) PSRAM→PSRAM via `kc_gfx.blit_window`: **flat 6.88ms / strided 7.02ms** (dead consistent).
- Flush: ~1ms (overlapped, #43).
- 60fps budget: **16.67ms**.
- Frame estimate: window copy 7 + sprites 2-4 + cart logic 2-5 + HUD ~1 ≈ **12-17ms**.

## Stage 1 — plain copy (~50-60fps)

**Primitive already landed:** `kc_gfx.blit_window(dst, dw, dh, src, src_w, sx, sy)` — flat per-row window copy from a wider pre-rendered buffer, bounds-clamped (commit `6205fc4`, no consumer yet).

Work:
- **Off-screen background:** a wide bg buffer the cart pre-renders the level into. `kc_gfx.blit_map` already takes `dst` as an arg, so the level can be baked into the wide buffer directly; decide whether to expose a draw-to-buffer target for the high-level verbs too.
- **Cart-facing API:** `set_camera(x, y)` + per-frame the engine does `blit_window(framebuffer, bg, cam_x, cam_y)` then the cart draws sprites on top. Decide the shape: explicit (`scroll_bg(buf, cx, cy)` at the top of `_draw`) vs a "scroll layer" abstraction the console manages.
- **Host parity:** a `blit_window` equivalent in `runtime/canvas.py` + the fake-gfx stub.
- **Demo:** a small scrolling-platformer `.kcart` to validate real-game fps.

Expected: **~50-60fps** for a lean scroller (the 7ms bg copy is ~42% of the budget, so busy scenes dip under 60). Big jump from today's ~30.

## Stage 2 — GDMA-async copy (solid 60)

The 7ms window copy is the one synchronous cost left. Hide it with a native **GDMA memory-to-memory** copy (PSRAM→PSRAM) that runs async while the CPU does sprite draw + cart logic — the same overlap trick that made the flush free (#43). Frame ≈ `max(7ms copy, sprites+logic)` → comfortable 60fps with headroom.

- Native module: GDMA mem2mem (the S3 AHB GDMA supports PSRAM — `CONFIG_SOC_AHB_GDMA_SUPPORT_PSRAM=y`). Kick the copy of the next window early, do sprite/logic, sync before flush.

## Memory

2×-screen bg = 307KB; a 10-screen level = ~1.5MB; against ~7.7MB free PSRAM. Fine.

## Notes / non-goals

- **ST7789 hardware scroll** (`VSCSAD`) is single-axis (the panel's vertical = landscape horizontal after rotation). Rejected for being one-axis; the window-copy is any-direction. Documented as the alternative if a horizontal-only platformer ever wants zero-copy scroll.
- Sprites stay immediate-mode; only the background uses the persistent buffer. Static screens are already free (#44 redraw gate). Action carts benefit from this; mostly-static carts could later opt into partial sprite redraw (separate).

Refs: #43 (flush solved + draw made native — this is the remaining "less pixel work" lever), #6 (runtime is NOT the FPS bottleneck — carts are render/pixel-fill-bound, see #43), #44 (extend-our-own-indexed-engine direction).

## Comments (5)

### nikola-j — 2026-06-28

## Stage 1 implemented (branch `feat/scroll-engine-54`, commit `eafb718`)

The plain-copy scroll engine is built + tested (host==device parity, 541 pass). Pending: on-device FPS measurement.

**API (host + device `make_api`, kept identical):**
- `make_layer(w, h)` → a draw target (a wider off-screen canvas) carrying the full verb set (`cls/map/spr/spr_batch/rect/circ/line/print/...`), built via the same `make_api` so it's pixel-identical to the main api. The cart pre-renders the level into it **once**.
- `draw_layer(layer, cam_x, cam_y)` → window-copies the visible `W×H` region into the framebuffer, camera **clamped to the world bounds** (no torn edge). Draw actors on top afterwards.

**Backend:** `Canvas/DeviceCanvas.new_layer` + `blit_window_from` — host copies palette indices, device uses the native `kc_gfx.blit_window` (with a memoryview fallback). `_LayerComp` backs the device layer (reuses `DeviceCanvas.__init__`).

**Demo:** `system_carts/scroll_demo.kcart` — a 2-axis scroller (auto-drift / drive) with an on-screen FPS readout, to validate the engine on hardware.

**Tests:** host==device window-copy parity (clamp edges + gfx on/off), host-api `make_layer`/`draw_layer` + clamping, device-source wiring grep, seed parity.

Next: flash + read the demo's on-screen FPS, then decide if Stage 2 (GDMA-async copy to hide the ~7ms behind sprite/logic work) is needed for a solid 60.

### nikola-j — 2026-06-28

## ⚠️ Stage 1 reverted from master — it hard-hangs device boot

Stage 1 (`eafb718`) was merged, then **reverted (`4bc0941`)** after on-hardware testing: the device **hangs at boot** — keyboard backlight comes on, **black screen, dead USB** (the classic SD/display-SPI first-flush hang signature). It persists **with the SD card removed** and after a **full-erase** reflash, so it's not a bad flash and not the SD seed.

### Bisect (on-device, T-Deck Plus)
- Reverting **only** the scroll commit (restoring `kid_runtime.py` + `gen_device_carts.py` to pre-scroll, keeping the OTA work) → **boots fine**. So the scroll engine is the cause.
- **Not the `scroll_demo` cart**: other spriteless carts (`beeper`, `tap_red`, `wifi`) boot fine, and the hang persists logic-wise from the code path, not the launcher icon.
- So it's the **`kid_runtime.py` scroll additions** — `DeviceCanvas.new_layer` / `blit_window_from`, the module-level `_LayerComp` / `_Layer` classes, and the `make_api` `make_layer`/`draw_layer` additions. These look **dormant at boot** (definitions + a `make_api` call for the wallpaper), and **host tests pass**, yet they hang the device. Exact mechanism is still unknown — device-specific.

### Next step to fix
Bisect *within* the kid_runtime additions on-device (fast incremental builds):
1. module-level `_LayerComp`/`_Layer` class defs only,
2. the `DeviceCanvas` methods only,
3. the `make_api` `make_layer`/`draw_layer` + ns entries only (these execute when the wallpaper's `make_api` runs at boot — prime suspect).
Likely candidates: a frozen-module interaction, or the `make_api` recursion (`make_layer` calls `make_api`) doing something unexpected when the namespace is built at boot. Once isolated, fix + re-add Stage 1.

Scroll code is preserved on branch `feat/scroll-engine-54` and at commit `eafb718`. The native `kc_gfx.blit_window` primitive stays in master (unused, harmless).

### nikola-j — 2026-06-29

## Resolution so far: engine kept on master (c1c7c50), demo cart deferred

The scroll **engine is back on master** (`c1c7c50`) — `make_layer`/`draw_layer` + `new_layer`/`blit_window_from` + `_Layer`/`_LayerComp`, host+device, **545 tests pass**, and it **boots + runs on hardware** with the existing carts. So the engine is good and stays.

What's deferred: the **`scroll_demo` seed cart**. Baking it into the firmware's frozen `carts_data` **hangs device boot** (black screen, keyboard backlight on, dead USB).

### It is NOT (all confirmed on-device / on-host this session)
- **the engine** — boots fine with the engine code present and no `scroll_demo`.
- **the SD card** — measured 7.5 MB/s writes; cart-sized write 0.36s.
- **the seed / SD write** — hangs with the SD empty, with 11 carts, and with all 12 **pre-seeded** (no write needed). So not a write.
- **the cart data** — 5,134 bytes, *smaller than 5 other shipping carts*, pure ASCII, normal keys.
- **render / scan / seed / Workstation-init code** — all reproduced fine on host with the 12-cart list including `scroll_demo`.

### Bisect
`OTA-only` boots · `Build A` (engine, `carts_data`=11) boots · `Build B` (engine + `scroll_demo` = `carts_data`=12) hangs. Only diff = `scroll_demo` in `carts_data` (`kid_runtime` byte-identical). ⇒ **prime suspect: a 12th-cart / frozen-module / device-import limit. UNPINNED.**

### Next steps
1. Functional device check of the engine: drop a `make_layer` cart on the **SD** (on SD it didn't hang — only baked-in did) and open it.
2. **Pin the hang**: is it the *count* (does any 12th cart hang?) or `scroll_demo`-specific? Add boot serial markers to locate the stop (`carts_data` import vs Workstation build vs first frame); check frozen-module/qstr/RAM limits at 12 carts.
3. Then re-bundle `scroll_demo` (source preserved at `eafb718` / branch `feat/scroll-engine-54`) + do Stage 2 (GDMA-async copy).

### Side note (separate)
Boot was slow (8–32s, variable) vs ~1.5s earlier — possibly an SD-scan/boot regression, unrelated to the hang. Worth a look.

### nikola-j — 2026-06-29

**Demo cart shipped + the scroll engine is hardware-confirmed.** Added **"Sky Run"** (`system_carts/scroll_demo.kcart`, commit `ba76c74`): a side-scroller that pre-renders a 2.5-screen-wide world into a `make_layer` once, then window-copies the visible slice each frame via `draw_layer`, with coins/flag/runner drawn on top as world actors.

On the T-Deck it runs at **~42 fps** (`render≈12.7ms`) vs Hop Quest's **~24–29 fps** (`render≈22–36ms`) — i.e. the window-copy beats a per-frame world re-render, exactly the win this engine is for.

Also resolves the old "scroll_demo cart hangs boot" note: that was the SD-prefetch boot bug (fixed in #56), **not** a frozen-module/12th-cart limit — the device now loads all **12 carts** clean and boots to the launcher.

### nikola-j — 2026-08-17

Closing: both stages shipped.

**Stage 1** shipped as the `make_layer`/`draw_layer` cart verbs (the "scroll layer" shape won) with Sky Run as the demo/validation cart — hardware-confirmed long since, and the launcher-boot hang once blamed on the 12th cart turned out to be the #56 SD-prefetch bug, not a frozen-module limit.

**Stage 2** (the GDMA-async copy) also shipped and is DEFAULT ON: `moy_gfx.copy_async`/`copy_wait` (native/moy_gfx/modmoy_gfx.c) with `LAYER_COPY_ASYNC = True` in `tdeck_panel.py`, wired through `device_canvas` with the sync path as the no-DMA fallback. The primitive names in the description predate the rename (kc_gfx → moy_gfx) but are the same kernels.

Where scroller performance stands per cart is #66's ledger (Sky Run rides it); nothing of this issue's work list remains.
