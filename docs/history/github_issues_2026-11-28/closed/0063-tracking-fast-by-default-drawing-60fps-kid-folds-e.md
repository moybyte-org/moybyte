# #63 — Tracking: fast-by-default drawing → 60fps (kid folds + engine levers, coupled)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-02
- **Updated:** 2026-07-04
- **Closed:** 2026-07-04
- **URL:** https://github.com/moybyte-org/moybyte/issues/63

## Description

Tracking issue for the coupled body of work that gets naive kid carts to 60fps. It merges two design docs and the current-state perf audit into **one ordered track**, because they are the same work seen from different angles:

- **`docs/perf_60fps_architecture.md`** — the *engine* ranking (why render is the wall, what levers exist).
- **`docs/fast_by_default_drawing.md`** — the *kid-facing* API folds that ride on those same engine primitives ("a perf lever a kid has to reach for is a failed abstraction").
- **This audit (web-view perf work, 2026-07)** — what's *actually left* given what already shipped.

## Why one track (the coupling)

Every remaining lever is a **kid-facing fold** *and* the **engine primitive it rides on** — you can't build one without the other, and they share machinery (`_Layer`/`blit_window`/`blit_batch`/`blit_indices`/`flush_dirty`):

| Kid fold (fast-by-default) | Engine primitive it rides | Perf-doc rank |
|---|---|---|
| Auto-batch `spr()` | `blit_batch` ✅ (exists) | Rank 2 |
| Auto-cache `map()` | `blit_window` / `_Layer` (#54) | — |
| Paint-image `background(img)` | **`blit_indices`** (new kernel) | — |
| (mostly-static screens) | **dirty-rect** `flush_dirty` | Rank 5 |

## Status: what already shipped (don't re-litigate)

The docs' "Rank 1/2" are **done** — this is why we're close:

- ✅ **Flush is hidden** — `DOUBLE_BUFFER` + `ASYNC_FLUSH` on & device-confirmed (`moy_compositor.py`); frame period ≈ `max(render, flush)`. (perf Rank 1 / #43)
- ✅ **Native sprite-batch** `blit_batch` (#43 lever 1 / perf Rank 2)
- ✅ **Native `map()`** `blit_map` (#32)
- ✅ **Scroll engine Stage 1** — `make_layer`/`draw_layer`/`blit_window`, Sky Run ~42fps (#54 Stage 1)
- ✅ Runtime decision: **stay MicroPython** (Lua is ~2× *slower* on Xtensa; the 3× lives in native code, not the VM) — #6 closed, perf §3/§7.2b

**Frame model to design against:** flush @320×240/80MHz = 15.4ms → **hard ~65fps ceiling** (thin margin). Flush is hidden, so **render is the sole wall, and it's draw-*call*-bound.** Every task below attacks render.

---

## The track (ordered by value/cost)

### Phase 0 — measure (cheap, informs the rest)
- [ ] **Confirm the flush overlap lands on real games, non-streaming** (`FLUSHBRK tx≈0`). Every clean `draw=6-7ms` number we have is from web *stream mode* (`flush=0`); we don't yet have non-streaming per-game FLUSHBRK. If `tx` isn't ~0 on the panel, there's ~8-15ms to reclaim for free.

### Phase 1 — kid-facing folds (make the naive loop fast)
- [ ] **Fold 1 — auto-batch `spr()`** — a state-break batcher coalesces contiguous `spr()` runs into one `blit_batch`; `moy.spr_batch` demotes to an alias. Cheapest, highest value; `sakura.moy` already proves the pixels (160→2 calls/frame, pixel-identical). *(fast_by_default §2; reuses `blit_batch`)*
- [ ] **Fold 3 — paint-image assets + `blit_indices`** — third asset type (`.moyimg`, 64-color MOY64 bitmap from the paint app), native `blit_indices` bakes indices→565 once at load (not 32,289 `rect()` calls), `spr(img)`/`background(img)` surface. Off the hot path; unblocks paint→game. *(fast_by_default §4)*
- [ ] **Fold 2 — auto-cache `map()`** — plain `camera()`+`map()` caches the rasterized tilemap (keyed by `tilemap.gen`/`sheet.gen`/`scale`) and window-copies on camera-only change; gen-bump re-rasters. Makes naive scrollers (Hop Quest) hit the Sky Run number **without a rewrite**. Biggest of the folds. *(fast_by_default §3; reuses `_Layer`/`blit_window`)*

### Phase 2 — engine ceiling levers (the last push to solid 60)
- [ ] **#54 Stage 2 — GDMA async window copy** — move the 7ms `blit_window` PSRAM→PSRAM copy onto S3 AHB GDMA (async), overlap with sprite/logic. Scrollers → solid 60. **Also accelerates auto-cached `map()` (Fold 2 rides `blit_window`).** *(#54 Stage 2)*
- [ ] **Dirty-rect flush adoption** — `flush_dirty`/`flush_rect` exist but `run_desktop` always full-frame-flushes. Redraw + flush only the changed region → break past the 65fps full-frame wall for **static/mostly-static screens** (launcher, editors, static-bg games, **and the static painted background from Fold 3 — its ideal case**). Largest architectural move; the umbrella that catches everything the folds don't. *(fast_by_default §1.4 / perf Rank 5 / #43 / #44)*
- [ ] **Turbo 160×120 internal mode** — per-cart `pixel_scale` flag, render at 160×120 + point-double on flush. 4× less render *and* flush; the cheapest headroom lever for action/effect-heavy carts. Default stays 320×240 (sharp UI). *(perf Rank 4 / §7.2a)*

### Phase 3 — heavy games / correctness / beyond-S3 (gated)
- [ ] **Native text primitive** — last non-native draw op; petme128 glyph-atlas blit; fixes device `scale`-ignored + clip + host parity. Editor smoothness (not a games-fps lever). *(#62)*
- [ ] **Cut per-frame Python (`O(entities)`)** — the `map()` evidence (381→1 calls didn't move Hop's fps) shows batching alone won't reach heavy-game 60. Options: viper/C helpers for hot per-entity math (light) → a data-driven native entity/animation layer (heavy). Gated; ties the runtime question. *(perf Rank 3 / §7.2c / #6, #11)*
- [ ] **2nd-core audio + PIE/SIMD kernels** — native C I2S task on core 1 (MP VM is single-core); optional ~40% PIE-tune of `moy_gfx` fill/blit. Late/modest. *(perf Rank 6/7)*
- [ ] **ESP32-P4** — the PPA (hardware 2D fill/blend/scale) removes the SPI wall and enables the index-framebuffer pivot the doc rejects for the S3. The honest path to heavy-game 60 + bigger screens. *(#58, #12)*

---

## Non-goals (recorded so they aren't re-litigated)
- **Index framebuffer pivot on the S3** — net loss under the async model (no hardware CLUT; convert lands on the render critical path). Only attractive on P4. *(fast_by_default §5)*
- **Switch cart VM to Lua for perf** — plain Lua on Xtensa is ~2× slower; buys authoring/compat (#11), not fps. *(perf §3.4)*
- **Tilemap-as-image codec** for painted backgrounds — superseded by paint-image assets (Fold 3).

## Docs
- `docs/perf_60fps_architecture.md` (engine ranking, frame math, VM/native split)
- `docs/fast_by_default_drawing.md` (the folds, acceptance criteria per fold)

## Related issues
#54 (scroll/Stage 2, open) · #62 (native text, open) · #58 (P4, open) · #12 (P4 board eval, open) · #11 (TIC-80 API, open) · #43 (draw-call ceiling, closed) · #32 (native map, closed) · #44 (own-engine decision, closed) · #6 (runtime, closed)

## Comments (9)

### nikola-j — 2026-07-02

**Phase 1 / Fold 1 — auto-batch `spr()`: implemented + host-tested.** ✅ (pending commit + on-device fps confirm)

A naive per-sprite `spr()` loop now coalesces into one native `blit_batch` automatically — kids never touch `spr_batch`.

- **Batcher** lives on the canvas (host `Canvas` + device `DeviceCanvas`): `spr_tile()` queues 1×1 sheet tiles; `flush_batch()` emits the run (lone item → direct `blit565`, run → `blit_batch`). `flip` is per-item (no break); sheet/colorkey/scale change breaks the run.
- **Flush wired at every trigger** (both backends, identical): every non-`spr` primitive + every `camera`/`clip`/`pal`/`palt` change, the Image/multi-tile `spr` path, explicit `spr_batch`, layer blits, and a present-time guard before `comp.flush()`. `pix()` flushes on read too (no stale reads).
- **Parity:** new golden-frame tests in `test_device_canvas_parity.py` cover every flush trigger, asserted host-batched == host-immediate == device-batched == device-immediate. Full suite **714 passed** (+4).
- **sakura.moy** reverted to a plain `spr()` loop (120 petals) — **0 pixel diffs** vs the old hand-rolled batch; manifest v4→5.
- `spr_batch` kept working (no `moy.*` namespacing — that's #11).

Not yet: commit, and on-device fps confirmation (flash) that the plain loop matches the old batch's frame rate.

### nikola-j — 2026-07-02

**Phase 1 / Fold 3 — foundation landed: native `blit_indices` kernel.** ✅ (pending on-hardware build confirm)

The decision-free half of Fold 3 (the "images are data, not draw calls" bake) is in: one native `moy_gfx.blit_indices` call converts a palette-index bitmap → RGB565, replacing the ~32k `rect()` replays. Landed in the kernel + both canvases + parity, ahead of its consumer (same pattern as `blit_window`/#54 Stage 1).

- `modmoy_gfx.c`: `blit_indices(dst,dw,dh,dx,dy,indices,iw,ih,pal565)` — opaque, clamped, out-of-palette skipped; registered.
- host `Canvas.blit_indices` (index copy) + device `DeviceCanvas.blit_indices` (PAL565_SW native path + memoryview fallback; flushes the Fold-1 batch first).
- golden parity (host == device-gfx == device-fallback) + spike-grep; full suite **716 passed**.

**Deferred — needs owner design decisions (doc §8) before the rest of Fold 3 can build:**
1. **`.moyimg` format** — raw / RLE / deflate compression? And does the paint app write it directly or via an export step?
2. **Background API** — `background(img)` sugar vs `spr(img)`-only (clarity vs composability)?
3. **Per-image 565 bake cache** — memory budget / how many baked images resident at once?

Once those are decided, the remaining Fold-3 work (asset type + paint-app save + loader/`gen_device_carts` + the `background()`/`spr(img)` surface + re-expressing `sakura`'s `_BG`) is straightforward on top of this kernel.

### nikola-j — 2026-07-02

## Hardware finding: the 60fps wall is now GC, not draw

On-device capture (T-Deck Plus) with the new `GC` diag line + web-headless PERF, running **Sakura** (120 float-physics petals over a baked layer):

**The draw path is solved.** Fold-1 auto-batch confirmed live — `BATCH flushes=1 sprites=120 maxrun=120` (all 120 petals coalesce into one native `blit_batch`). `draw_layer` is a flat copy. Sakura's *steady* render is ~30ms → **~29fps is already achievable**.

**What actually caps it is the garbage collector.** Same 120 petals, no workload change, framerate collapses 29→12fps and *stays* there:

| regime | logic | render | fps |
|---|---|---|---|
| fresh (~first 6s) | 5ms | 30ms | **29** |
| after GC warms up | 33ms | 70–94ms | **12** |

New `GC` line explains it:
```
GC collect=71ms  live=407k   ← launcher idle (runs smooth: rarely churns)
GC collect=143ms live=902k   ← sakura, local
GC collect=207ms live=907k   ← sakura, web (WiFi buffers add live)
```

- **`gc.collect()` costs 143–207ms** = 1.5–2.5 dropped frames every time it fires.
- Cost is **~linear in the LIVE set** (71/407 ≈ 143/902 ≈ **0.16 ms/KB**) → **mark-dominated**, not sweep. So the lever is *shrinking what GC has to mark*, and *fewer/cheaper collects* — **not** touching kid code.
- The kid's per-frame float physics boxes ~1800 transient floats/frame → trips auto-GC every few seconds, and the big gc-heap buffers fragment the heap so even steady-state allocs slow down (the sustained 5→33ms logic sag).

**Direction (locked): fast by default.** Kids write the obvious float loop; the *engine* absorbs it. So we do NOT rewrite carts in fixed-point — we get the big pixel buffers *out* of the GC-scanned heap so collect stays cheap and the heap stays unfragmented.

### Engine lever: big pixel buffers off the GC heap (via `moy_alloc`)
The compositor framebuffers are already off-heap (`moy_alloc.malloc_dma`, PSRAM DMA) — that path is proven every frame (`DeviceCanvas` draws into a `moy_alloc` memoryview via `framebuf`/`moy_gfx`). The remaining big gc-heap objects a cart keeps live:

- [x] **Scroll/paint layer buffer** (`_LayerComp._buf`, 150KB) — was a raw `bytearray` in the gc heap. Now `moy_alloc.malloc_dma(nbytes, lcd_bus.MEMORY_SPIRAM)`, gc-heap `bytearray` fallback on host / no-allocator (non-regressing by construction). **← first increment, pending hardware measure**
- [ ] Cached paint `Image.pix` (~75KB for a full-screen bg) — retained in `_img_cache` after bake; tangled with the web imgref re-serve path, so move carefully.
- [ ] Per-sprite pre-scaled RGB565 caches.

**Expected on hardware:** sakura's `live` drops ~150KB → `collect` drops proportionally, and (the bigger hoped-for win) less fragmentation recovers the steady-state alloc speed → the 29fps regime holds longer instead of sagging to 12. Measure the `GC live=`/`collect=` line + sakura fps after flashing; expand to the image/caches if the layer move alone doesn't close it.

*(If mark-dominated collect can't be made cheap enough by off-heap alone, the fallback engine lever is a smaller GC arena — but that risks OOM on buffer-heavy carts, so off-heap buffers come first.)*

### nikola-j — 2026-07-02

## ROOT CAUSE FOUND: call-frame heap spill, not GC, not draw — fix: native `spr_gate`

Measured tonight on a **XIAO ESP32-S3** (stock MicroPython v1.28, `ESP32_GENERIC_S3-SPIRAM_OCT` — the same board variant the T-Deck build uses), by replicating sakura's exact loops:

### The mechanism
A MicroPython call whose frame (params + locals + VM stack) exceeds **~11 machine words heap-allocates that frame on every call**. On a warm, fragmented heap, finding a *contiguous multi-block* hole walks the allocation table:

```
warm f8, trivial body:      9 µs/call   (frame fits C stack)
warm f8, real body:      1536 µs/call   ← frame spills to gc heap
warm tuple append:        5.4 µs        (pool-sized: innocent)
floats:                   no alloc      (REPR_C packs them in the pointer)
```

The kid API's 8-param `spr` closure **and** `spr_tile` both spill → **2 heap-spilled frames per sprite** → the kid's naive 120-petal loop:

```
sakura _draw replica, cold heap:   29 ms
sakura _draw replica, WARM heap:  150 ms   ← the 29→12fps collapse, reproduced
4-param no-op python spr, warm:   2.4 ms   (small frame: fine forever)
C-function spr proxy, warm:       2.0 ms   ← the answer
```

Everything else was a symptom: GC collect cost (live-set mark), the "js phantom", the off-heap layer (real but ~10% of the story). `@micropython.native` on kid code: only −20% (dead end). The pure-Python squeeze: 29→17.6 ms cold, still spills warm (dead end).

### The fix (SHIPPED on master, host-tested; hardware pass pending)
**`moy_gfx.make_spr_gate`** — the kid's `spr` global IS now a C callable (the numpy doctrine: write Python, C underneath):
- hot path parses `(n, x, y[, colorkey[, scale[, flip]]])` — ints *or* floats — clamps to int16, appends a quad to the batch `array('h')`: **zero Python frames, zero allocation** (~2–5 µs/call)
- Image sprites / `w,h` spans / kwargs delegate verbatim to the old Python closure (pixel-identical semantics)
- `blit_batch` grew an **array mode**: draws the whole run straight from the queue, no tuples ever materialise
- run breaks (state change / writer change / full queue) go through Python `begin_batch` — rare
- kid API unchanged: same `spr()`, same 120 petals — **fast by default**

Predicted on T-Deck: sakura `render` 72 ms → ~10 ms (layer copy 7 + batch 2 + loop ~2); `logic` ~30 ms is now the ceiling (kid float physics, alloc-free — untouched for now).

### Verification path
- 729 host tests green (parity fake mirrors array mode).
- `run_perf_bench` bench-mode build (`MOYBYTE_BENCH=1`, self-terminating → REPL) + one-shot **CALIB** diag (`call4/spill/tup/arr/flt`) shipped for on-hardware cost-model capture.
- XIAO validation attempt tonight hit a USB wedge (TinyUSB CDC died mid-esptool-reset; no root/no hands to reset) — bench image preserved as `dist/current/moybyte-BENCH-xiao-app.bin`, flash after a replug.
- Next: flash T-Deck, read `CALIB`/`DRAW2`/`PERF` for sakura — expect the warm-draw collapse gone.

### nikola-j — 2026-07-03

**Unix-MicroPython verification (tonight, no hardware needed):** `moy_gfx` now builds into MicroPython's **unix port** (`native/moy_gfx/micropython.mk` + `tools/bench_unix_mp.py`), so the ACTUAL device engine + ACTUAL C `spr_gate` ran under the real MP VM/allocator on the PC:

- `make_api` wires the real C gate (`type(spr) == spr_gate`)
- **pixel parity: C gate vs Python path IDENTICAL** (state breaks, floats, clamps, invalid tiles)
- **coalescing: 120 petals → ONE `blit_batch`** through the C path
- hot path allocation-free: draw 0.28 → **0.05 ms** on x86

Evidence chain now: S3-measured pathology (XIAO) + S3-measured C-call cost proxy + real-VM/real-C correctness (unix port) + 732 host tests. Remaining: the on-device fps read (T-Deck flash / XIAO replug — image built and ready).

### nikola-j — 2026-07-03

## ✅ HARDWARE-CONFIRMED on T-Deck: spr_gate doubles sakura's fps, warm-up collapse GONE

Measured on the real device, real Sakura, real panel (2026-07-03):

| metric | before | **after (measured)** |
|---|---|---|
| `render` | 61–94 ms warm | **11.6–12 ms** |
| Python loop inside `_draw` | ~65 ms | **~2.7 ms** (render − `DRAW2 layer=7.0` − `batch=1.9`) |
| fps | 24 → sag to **10–12** | **22–26 sustained** — no warm-up sag across 25 s with GC collects landing |
| BATCH | 1/120 | 1/120, now via the **C gate** |

**Pathology confirmed on-target:** `CALIB call4=681 spill=32688 tup=1350 arr=560 flt=773 us/100` → normal 4-arg call **6.8 µs**, frame-spilled call **327 µs (48×)** — on a *fresh* boot heap. (XIAO warm measured 1536 µs; the T-Deck's frozen-flash/PSRAM regime makes even cold spills expensive.) GC (`collect=131ms live=753k`) unchanged and fps holds anyway — symptom, not disease, as diagnosed.

**Goal state:** kid API unchanged, 120 petals unchanged, sakura now runs at Battle City speed. Fast-by-default doctrine held: the naive `for p in petals: spr(...)` loop IS the fast path.

**Next ceiling (scoped, not started):** `logic` = 30–43 ms — the kid's `_update` float physics at raw interpreter speed (XIAO clean: 13.5 ms → T-Deck ~2.5× = frozen-flash XIP + PSRAM cache regime). Levers if >26 fps is ever needed: sdkconfig cache tuning (helps every cart), or accepting ~25 fps as the busy-cart budget. `@micropython.native` measured −20% only.

Closes the fast-by-default drawing track's device verification. XIAO note: its stock TinyUSB build cannot enter ROM download over USB (known MP limitation, discussion #13402) — physical B button required; it stays a REPL-only bench.

### nikola-j — 2026-07-03

## Hardware verdict on the three-lever build (evening pass, 2026-07-03)

Three flash cycles on the T-Deck, each isolating one variable:

**1. Full lever build (32KB icache / 64KB dcache / 64B lines + GDMA layer copy):** Sakura 29-34fps (from 22-26), Sky Run 55-61, `DRAW2 layer=0.04ms` — but **horizontal garbage bands on every screen**.

**2. Same but 32B cache lines (a7d9dde):** bands reduced but present; worst in Sakura, almost none in Battle City. Bonus finding: 32B lines are FASTER for the interpreter (Sakura logic 13-21ms vs 24-39ms on 64B — narrower lines suit scattered heap access). Sakura hit 36-38fps.

**3. GDMA layer copy disabled (910f60c): bands GONE everywhere.** Root cause: the async layer copy is a second GDMA engine doing a full-throttle PSRAM->PSRAM 153KB blit kicked exactly as the panel DMA starts its own 153KB PSRAM read — the SPI FIFO starves and clocks out garbage rows. The cache writeback is explicit and complete (the spi_master patch), so this was bandwidth starvation, not coherency. Current: Sakura 24-25fps clean, Sky Run 47-48, Hop Quest 32, Battle City 26-31.

**Kept:** cache-size doublings (the real lever), 32B lines, spr_gate, GC cadence. `MOYBYTE_CACHE_GEOMETRY=fast|stock` build knob for future A/Bs.

**Next levers:**
- **Internal-SRAM bounce flush** (panel DMA never reads PSRAM): the structural zero-bands fix, AND it re-enables the GDMA layer copy — which measured as a double win: ~7ms copy hidden + ~15ms of logic (the CPU sync copy streams 153KB through the 64KB dcache each frame, evicting the interpreter working set; the GDMA path kept it warm — logic 13-21ms vs 29-41ms). Recovering both puts Sakura back at ~36fps with zero bands. Needs an ISR-driven band feeder in C.
- **Sakura micro-stutters every couple of seconds** (user-observed): not the explicit gc.collect sites (all one-shot); next diagnostic build gets a hitch logger (any frame >80ms with breakdown).

### nikola-j — 2026-07-04

Closing note from the #66 thread: the goal ('run sakura at an ok frame rate without changing the API or lowering parameters') is now comfortably exceeded — **36-38fps sustained, smooth, zero artifacts**, hardware-confirmed. The full lever chain: native spr_gate (frame-spill), cache-size doubling, SRAM-bounce flush (banding), GDMA layer copy, and REPR_C unboxed floats (the micro-stutter — 73KB/frame of float boxing → 92x less). Kid code never changed. Current state lives in the #66 ledger.

### nikola-j — 2026-07-04

Closing — the tracking goal is met and exceeded, hardware-confirmed by the owner (2026-07-04).

**Goal was:** run sakura at an ok frame rate, same API, no lowered parameters. **Result: 36–38fps sustained, smooth, zero artifacts** (from 10–12fps with stutters at open). The chain that got there, each engine-side with the kid API untouched:

1. **Native `spr_gate`** — the warm-heap call-frame-spill pathology (a >11-word MicroPython call frame heap-allocates EVERY call; ~1.5ms/call on a fragmented heap). The kid's `spr()` became a C callable feeding the batch array. 10–12 → 22–26fps.
2. **Cache-size doubling** (32KB icache / 64KB dcache; 64B lines tried and reverted — corrupted the PSRAM flush AND ran slower).
3. **SRAM-bounce flush** — panel DMA reads only internal bounce buffers; PSRAM contention can't band the screen; re-enabled the GDMA layer copy (double win: copy hidden + warm dcache).
4. **REPR_C unboxed floats** — the micro-stutter: REPR_A boxed every float result, sakura's `_update` churned 73,556B/frame, and the heap-wrap collect (130–175ms) fired every ~1s inside cart logic. 92x churn reduction; float math faster (logic ~11ms). 22–26 → **36–38fps smooth**.

The remaining folds/levers (native text #62, map #32, dirty-rect) continue under the **#66 performance ledger** (living current-state + lever ranking). Diagnostics that found all of this (HITCH/DRAW2/CALIB/raw phase split) are in the tree, gated behind perf_capture.
