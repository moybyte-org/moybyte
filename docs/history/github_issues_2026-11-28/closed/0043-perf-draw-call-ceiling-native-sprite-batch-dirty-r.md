# #43 — Perf: draw-call ceiling — native sprite batch + dirty-rect + the runtime question

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-06-28
- **Closed:** 2026-06-28
- **URL:** https://github.com/moybyte-org/moybyte/issues/43

## Description

## Perf: the draw-call ceiling — sprite batching + the runtime question

On-device perf after tonight's work (T-Deck S3, MicroPython):
- **Render fixed** (banded `_frame` flush, #40) and **flush optimized** (#33: SPI 40→80 MHz; banded slices). The panel runs fine at 80 MHz.
- Battle City **12→14 fps**, Hop Quest **~11→14-15 fps**.

### Frame budget (≈67 ms / 15 fps now)
- **Flush ≈ 15 ms (~22%)** — 153 KB × 8 ÷ 80 MHz. Bandwidth-bound: band *count* barely matters (10→5 bands moved FPS 11→12). The flush is essentially done; further gains are marginal.
- **Draw ≈ 50 ms (~75%) — the wall now.** Per-frame: `cls` (native), `map()` (native, #32), **N × `spr()`** (one MP→C call each), and the cart's Python (AI/entity updates/HUD). FPS **dips on effects** = more sprites (explosions) = more `spr()` calls — confirming it's draw-*call*-bound (matches the earlier #32 finding: the gate is MP→C call count, not pixel fill). Not audio (Hop has none and behaves identically).

### Levers (draw side)
1. **Native sprite batch (the big systemic lever)** — a `spr_list`/draw-list primitive that submits N sprites in ONE MP→C call, the C kernel loops + blits all. This is the sprite analog of `map()` (#32, which collapsed 381 tile calls → 1). Directly kills the effect-dips and helps every sprite-heavy game. Real work: a `kc_gfx` kernel + API + both backends + carts adopting it.
2. **Drop the per-frame full-frame copy** — the banded flush does `_frame[:] = _fb` (153 KB PSRAM→PSRAM, ~3 ms) each frame. Removable IF the SPI byte-swap (`rgb565_byte_swap`) doesn't modify the source in place (the old code believed it did → needs verifying). Low priority (~3 ms).
3. **Cart Python** — AI/entity loops are interpreter cost; per-cart (fewer entities / simpler logic), not systemic.

### The honest ceiling
S3 + MicroPython + **full-screen redraw** tops out around **~15-25 fps** for sprite games. We're at 14-15. The sprite-batch lever might push the busy frames toward the low 20s. Breaking meaningfully past that (30-60 fps) needs an architectural move, not a tweak:
- **Dirty-rect rendering** (only redraw what changed) — the compositor already has `flush_dirty` (design doc: 73-91 fps for a dirty band vs 21-28 full-frame). Huge for mostly-static screens (launcher/editors, some games), but full-action games redraw everything → no help there.
- **A faster runtime** — the per-frame MicroPython interpreter cost is a real part of the draw. This is concrete evidence for revisiting the deferred runtime decision (#6: Python-first, Lua/native switchable). If 30-60 fps action games are a goal, that's the lever.

### Recommendation
Flush work is done. Next perf investment = **(1) native sprite batch** (biggest systemic win, #32-style) and **dirty-rect flush for static screens**. Accept ~15-25 fps as the v1 ceiling for full-redraw sprite games; treat 30-60 fps as gated on the **runtime question (#6)**, now backed by real device data.

Related: #32 (native map() — the tilemap analog), #40 (flush/memory), #33 (SPI clock — done), #6 (runtime decision — the ceiling argument), #16 (audio — confirmed NOT the bottleneck).

## Comments (4)

### nikola-j — 2026-06-26

## Device data tempers the sprite-batch payoff (from #32 testing)

First on-hardware FPS with the native `map()` primitive merged: **Hop Quest ~12, Battle City 14–15.** The `map()` work collapsed Hop's ~381 per-tile calls → 1, which #32 predicted would push Hop to ~18–22 if it were draw-*call*-bound. It landed at ~12.

**Conclusion: Hop is not primarily draw-call-bound** — so the **sprite-batch lever (this issue) will likely underdeliver** the same way (batching N sprite calls → 1 won't move FPS much if dispatch count isn't the wall). The real ceiling is the **SPI flush (~15 ms @ 80 MHz, bandwidth-bound) + per-frame MicroPython cost** in the cart/loop.

**Re-prioritizing the levers accordingly:**
- **DMA double-buffering / flush-overlap (#44 step 3)** — hides the ~15 ms flush under the next render = the biggest free win, doesn't depend on call count.
- **Runtime cost (#6)** — the per-frame interpreter cost is now concrete (Hop has no sprites-heavy load yet sits at 12); this is real evidence for the deferred runtime question if 30+ fps action is a goal.
- **Sprite-batch (this issue)** — still worth doing for genuinely sprite-*count*-heavy frames (Battle City explosions), but demote it below flush-overlap; measure before investing heavily.

Keeping this OPEN but lower priority than #44 step 3.

### nikola-j — 2026-06-27

📊 **Real device numbers (FLUSHBRK + PERF), Battle City / Hop / Beeper:**
- Flush **28 ms** = **copy 10.5 ms** (`_frame[:]=_fb`) + **tx 17.4 ms** (~80 MHz — clock is fine). The copy is removable (double-buffer).
- Draw **38–63 ms** (varies with activity) — **the real wall**, serialized with flush → ~12–14 fps.

**Lever status:** DMA double-buffer (in progress) → removes the 10.5 ms copy + hides the 17.4 ms tx → frame ≈ render; expect ~13→~20 fps and the flush off the critical path. After that the fight is the ~50 ms draw → low-res (160×120) + native sprite-batch + lighter per-frame Python. Sprite-batch alone won't fix it (the `map()`=12fps result), but combined with low-res it's the path to 30→60. Full plan: `docs/perf_60fps_architecture.md`.

### nikola-j — 2026-06-28

## Device-confirmed: chrome cache result (the unified-bar icons-as-cached-sprites, #46)
- **chrome draw cost: ~18ms → ~5ms** (Battle City / Beeper / Hop Quest all ~5.0ms). The ~120 glyph run-rect MP→C calls/frame are gone (icons are now ~12 cached sprite blits).
- **FPS:** Battle City 15→~18, Beeper ~16→~20-22, Hop Quest 15→~20.
- The gain is **diluted by the fixed flush floor**: frame = draw + flush, and flush is a hard ~20ms (153KB PSRAM→SPI). Battle City draw 46→33, +flush 20 = 53ms → ~19fps (not the 30 a draw-only reading suggests).
- **DRAWBRK also settled the runtime question (#6):** cart logic (`upd`) is ~1-2ms — the MicroPython interpreter is NOT the FPS bottleneck, so a Lua/native rewrite buys ~0 fps.

## What's left (both BANDWIDTH-bound, not call-count)
- cart draw ~25ms (Battle City: `cls` 153KB + `map()` field fill + sprites) — PSRAM fill.
- flush ~20ms — PSRAM→SPI.

Only **dirty-rect** (redraw + flush ONLY changed regions) cuts these. Big for static-background games (Battle City's brick field never changes; only tanks/bullets move) — ~no help for full-screen scrollers (Hop Quest). This is the path past ~20fps at full-res; **60fps full-frame remains physically impossible** (flush 20ms > the 16.7ms budget). Sprite-batch (this issue) + chrome cache are done; dirty-rect is the remaining lever.

### nikola-j — 2026-06-28

## Shipped — on master (branch `perf/flush-psram-overlap-43`, merge `b866ada`)

This issue's premise has been substantially resolved, and one of its key assumptions was overturned by on-device measurement.

### Flush — the issue said "done at ~15ms, bandwidth-bound." It wasn't, and it's now ~1ms.
The real serializer was **not** SPI bandwidth: every `tx_color` does `spi_device_acquire_bus` (waits for the device's in-flight DMA), and esp_lcd/spi_master **bounces PSRAM TX buffers into the tiny internal DMA heap** (so a 153KB frame NO_MEM'd → forced banding, which can't overlap). Fixes:
- esp-idf patch (`patches/spi_master_psram_tx_dma.patch`, applied by `build.sh`): DMA the PSRAM framebuffer **directly** (no bounce) + `esp_cache_msync` writeback.
- `kc_compositor`: register a bus completion callback (async `tx_color`) + ship the whole frame in **one** `tx_color` so the panel DMA overlaps the next render. 64-byte-aligned framebuffers (fixed a tail artifact). PAL565_SW (byte-swap folded into the LUT, bus swap off).
- **Result: flush ~20ms → ~1ms, fully overlapped (drain `tx`→0.06ms).**

### Draw — made fully native; the actual bottleneck wasn't what the issue guessed.
- **Native sprite-batch** (lever #1) was already implemented + adopted (Battle_City uses `spr_batch`).
- The real draw wall for primitive-heavy carts was that `circ`/`circb`/`line` were **per-pixel/per-scanline Python rasterizers** (hundreds of MP→C calls each). Moved into `kc_gfx` (one C call/shape, host-parity tested). tap_red: render 50ms → 16ms.
- **DRAWBRK** now splits per-frame cost into `logic / render / audio / chrome`. The data shows **every cart is RENDER-bound (logic <3ms)** — i.e. genuine pixel-fill, NOT the interpreter. `print` is already a single native `framebuf.text` C call, so it's not a lever either.
- `fps_cap` 30 → 60.

### Results (vs this issue's baseline)
| Cart | before | after |
|---|---|---|
| Battle_City | 12-14 | **26-28** |
| Hop_Quest | 11-15 | **30** |
| Tap_Only_Red | ~16 | **38** |
| Star_Catcher | — | **39** |
| Beeper | — | **33** |

### The runtime question (this issue → #6): refuted for current carts
The issue argued 30-60fps is "gated on the runtime (#6)." The DRAWBRK split shows cart **logic is <3ms** everywhere — the frame is spent on **pixel fill**, not the MicroPython interpreter. So a faster runtime (#6) is **not** the FPS lever for these carts (commented on #6).

### Remaining draw lever = LESS PIXEL WORK
Everything in the hot path is now native and near the memory floor for full-screen 320×240. The way past it is fewer pixels per frame:
- **Scrolling games at 60fps → #54** (scroll engine: pre-rendered background + `blit_window` window-copy + sprites; the `blit_window` primitive already landed here). Measured window copy ~7ms.
- Dirty-rect for static screens already exists (`flush_dirty`) but is moot now that the flush is free.

Closing — the draw-call ceiling work (flush overlap, native sprite-batch, native vector primitives, profiling) is done. The 60fps-scroller follow-on is #54; the runtime is tracked in #6.
