# #163 — Native span-batch verb: fill_rects over a packed array — the editor-tab dispatch lever

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:editor, area:p4, build:device
- **Author:** nikola-j
- **Created:** 2026-07-27
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/163

## Description

The concrete next lever that falls out of the post-L2 re-sweep (#58, 2026-07-27): **editor-tab drag frames (blocks/map 72ms ≈ 14fps) are now the device's worst steady-state numbers, and tab transitions (240–250ms) its worst clicks** — and both are per-call dispatch, not pixels or bandwidth (the L2 flag took the memory half; these medians are what's left).

## Evidence (all on glass, #58 / `tools/p4_attrib.py` / `docs/ui_damage_model_v1.md` §0.05–0.07)

- 50–75% of every editor frame is dispatch: map 960 fills = 74.4ms wall with only 31.7 in-kernel; blocks 409 fills, 65.2ms of dispatch. The kernel never exceeds half the wall.
- The map grid's 22.4ms of kernel time is a 13.4ms byte-floor + ~8ms of penalty for writing 28px strips across a 2048-byte stride — the win is **fewer AND WIDER spans**, contiguity as much as call count. Estimated 22 → 14ms on the grid alone.
- The native draw gates (#155) already removed the per-call Python frame (rect 50 → 8.3µs); a batch removes the remaining per-call boundary and enables span merging.

## Shape

The sixth instance of the pattern this codebase has won with five times (`spr_batch` #43, `spr_gate` #63, `blit_map`, `decode_runs`, `blit565`): **raise the verb's level so one call does what N did**, keeping the Python description portable. `moy_gfx.fill_rects(<packed int16 quads + color>)` + a host `canvas.py` equivalent (host == device invariant; the web recorder declines the fast path like `spr_gate` does).

Serves: the map grid, the blocks outline, the glyph spans (`chrome._blit_glyph` already precomputes span lists — feed them straight in), Paint's palette/tool rows, the scene tile palette.

**Lever #2 in the same family: the scene renderer** — the most expensive single phase on the device (47.9ms), paid by BOTH the Scene and Blocks tabs.

## Done when

- [ ] Kernel on both boards + host parity (byte-identical goldens)
- [ ] Editor tabs re-swept on glass (`tools/p4_surface_sweep.py`), #58 ledger updated
- [ ] Transition clicks re-measured (`tools/p4_clicks.py`) — tab_map/tab_blocks should drop with the same calls

## Comments (5)

### nikola-j — 2026-07-27

## Verb landed + first two conversions measured (2026-07-27, `04998c4`) — and the honest verdict reframes this issue

**Shipped:** `fill_rects` on all seven canvas surfaces (C `DrawCtx` method over the same `gate_fill` as the rect gate; host; device native lane + fallback; the four web recorders; `RecordingLayer._VERBS` — the `__getattr__` trap fired exactly as predicted, 60 bar pixels missing from the web replay until the verb joined the forward list). Converted: **chrome glyphs** (cached quad pack per `(kind, fs)`, one call, theme ink as the call-level override) and the **map grid** (≤3 merged bg quads + the rectb lattice, geometry memoised on its pure key, sprite loop in-bounds-only). Pixel identity proven by the #39 goldens + the glyph bit-walk oracle + web crosschecks; on-glass suite 15/15.

**Measured on glass:**
- map content draw: **51.1ms wall / 20.9ms dispatch / 992 fills** vs the recorded 64.6 / 34.0 / 960 — but that recording predates #159's L2 flag, so the clean attribution of the −13ms is L2 + conversion jointly.
- frame-level sweep medians: **unchanged within the 4ms quanta** (map 76 vs 72, blocks/settings wobble, sprites 52 = the 07-27 record).

**The reframe this forces:** the per-call arithmetic that motivated this issue (17 rects per glyph, 780 grid calls) was largely PRE-GATE. The native draw gates already collapsed a call to ~2–8µs, so batching an already-gated surface buys single-digit ms — real, but not the 22→14 the estimate promised (that estimate also priced the contiguity win, which the lattice's scattered 1px writes structurally can't collect). The verb still earns its keep as API: hosts/fallback paths, the smaller-font future (#155's batch-first-then-shrink argument), and every future surface written against it.

**New hardware lesson (recorded in the memo comment + worth generalizing):** emitting the lattice as 52 full-height 1px vertical lines cost **+16ms** — a 1px column-major write fetches one cache line per row (~3.4MB of traffic for ~53KB of pixels). Band-ordered per cell-row (writes confined to an L2-resident ~122KB window) it vanishes. Corollary for all future quad emission: **order quads by Y-band, never by column.**

**Remaining, re-ranked:** the *scene renderer* (47.9ms, two tabs) is now clearly the biggest single prize on this issue — it was never gate-optimized and its win doesn't depend on the pre-gate arithmetic. Then the clicks (tab_map 240 / tab_blocks 252, content-build bound). One watch-item: the map sweep's worst frame read 250ms once post-conversion (first-paint + memo build?) — check `tab_map` clicks next session before trusting it.

### nikola-j — 2026-07-28

## Data point from #167: the narrow-span penalty on the S3 looks smaller than assumed

Two findings from tonight's software-3D work bear directly on this issue's premise.

**1. `fill_rects` had no native lane on the T-Deck root canvas at all.** `DeviceCanvas._install_draw_gates` returns early when `_pump` is set — which is exactly that canvas — so `DrawCtx.fill_rects` was unreachable there and every caller silently took the Python fallback of one interpreter `rect()` per span. Fixed with `moy_gfx.fill_spans`, a standalone kernel shaped like `circ`/`line` (buffer, camera, clip as plain args) that works gated or not. On a 160-span cart frame: fill bucket **10.5ms → 0.03ms**, frame 66 → 45.5ms.

**This issue's targets are on that board.** The map grid (~960 fills) and blocks outline (~409) go through the same path, and #163's dispatch numbers were taken on the P4 where the gate *is* installed. The T-Deck editor has been paying full interpreter dispatch for all of them, and is worth re-measuring now the lane exists.

**2. The contiguity effect may be weaker than this issue assumes — at least on the S3.** I built a row-major variant (`fill_cols`) specifically to exploit "fewer AND WIDER spans, contiguity as much as call count", and A/B'd it against span-major on byte-identical spans: **3.6ms span-major vs 5.6ms row-major, 0.6×**. Row-major lost, because an O(rows × n) membership scan costs more than the locality it recovers.

Backing that out: the narrow-span penalty measures ~120ns/px against ~74ns/px for wide sequential fills — roughly **1.6×, not the several-fold effect** I had extrapolated. Enough to prefer wide spans when free, not enough for a dedicated code path.

Caveat: this is the **S3**, which has no L2. #163's stride measurements were on the P4 (256KB L2 after #159), so the two boards may genuinely differ here — per #77's rule that per-board verdicts don't transfer. The 22.4ms → estimated 14ms grid win in this issue's body is a P4 number and is not challenged by any of the above; only the generality of "contiguity dominates" is.

### nikola-j — 2026-08-04

**Owner call 2026-08-04 — implicit over explicit.** With moy-spec public, the cart API should not grow more dispatch verbs from the console side: kids write naive code and MOYBYTE finds a way to optimize it. This is the console's answer to SPEC.md §6.1's unresolved question 0, in the direction the spr precedent already points (the Lua `spr` binding auto-batches, which is why `spr_batch` was demoted from core 0.1): the batch family is an optimisation the ENGINE owes the cart.

Consequences for this issue's remaining work:
- The cart-side lever is a **rect auto-gate** (the #63 spr-gate's twin): consecutive `rect()` calls collect into a span pack, flushed as one batched fill on any read/state change/other verb — a naive rect loop becomes one MP→C crossing with zero new API. Same trap as the spr gate: the web TeeCanvas declines the fast path.
- Chrome/scene-renderer conversions proceed as planned (internal call sites, no API surface).
- `rect_batch`/`spans` remain console-side extensions (they serve #167's raycaster) and the console does not push them for promotion — **whether they enter moy core stays the spec's own §6.1 call** (they are promoted if and when moy-core promotes them, e.g. for hosts that cannot batch implicitly). `col_batch` is not built as a verb here — if column-shaped batches need reordering, the engine Y-band-orders quads internally (this issue's 2026-07-27 hardware lesson) without the cart declaring anything.

### nikola-j — 2026-08-04

## The 2026-08-04 S3 session: one revert, one unlock, and the Lua convergence (`7d35db3` → `7c5c8cf`)

Three flashes, each with an owner verdict, closing this issue's S3 half.

**1. The scene renderer converted** (`7d35db3`, kept): the tilemap backdrop's `tile_image`+`spr` pair became a `spr_tile` run (one native `blit_batch` instead of an Image-blit crossing per cell), and the tile palette's ~250 per-call verbs became a memoized quad pack — one `fill_rects` for the cell bgs, one `spr_tile` run for the stamps, one `fill_rects` for the borders. Cells are disjoint, so the phase split is pixel-identical (pinned by the responsive-editor goldens). Owner: "blocks and scene tabs work great".

**2. The rect auto-gate: tried, measured, REVERTED** (`c2eac2f`). The "implicit over explicit" reading suggested a Python-side span collector under `rect()` (the #63 sprite batch's twin). Three-build Bench ladder, same board: no gate 65µs/op → gate v1 73–75 → gate v2 85 — the interpreted 5-subscript-store append costs MORE than the native crossing it saves, in the gate's BEST case, and the owner felt it (Brick 55→52, the HUD's spr/rect alternation flushing lone spans through the 15-arg kernel). **That closes the "batch it in Python" family for good**: the sprite auto-batch wins because its append is in C. Kept from the experiment: the parity fake's `fill_spans` transcription + a rect/sprite overlap-order pin.

**3. Door 1 — the C gates land on the T-Deck ROOT canvas** (`7c5c8cf`). The gates were refused there ("_fill pokes the SRAM-bounce pump; a C gate has no cheap way back into Python"). The per-op poke was never load-bearing — the pump only FEEDS the in-flight partial flush; starvation = a longer synchronous `comp.flush()` tail, never a glitch. `DrawCtx.set_pump(fn)` upcalls `pump_if_pending` every 16 gated ops (~128µs — denser than the old per-fill pokes whenever >2 fills run). On glass: **rect 65→~26µs/op, pix 72→8.5, print ~140→54**, menus clean, zero banding, Brick better, Letter Blitz "excellent performance" (the most text-bound cart).

**Door 2 fell out of door 1.** The cart API binds `rect/rectb/print/pix` straight to canvas verbs, so the Lua bridge's registered callables BECAME the C gates. Measured with the new **Bench Lua** twin (line-faithful port, same LCG workloads): game phase **55.5 (py) vs 55.6 (lua)**, per-verb deltas of marshalling pennies (rect +7µs, print +16µs — the string marshal; `pix` is FASTER from Lua, 6.2 vs 8.5 — the Lua loop beats MicroPython's). **Neither language is verb-bound anymore.** The remaining 18ms frame is the structural floor (cls PSRAM bandwidth ~3.4ms + flush + loop wrap), which has no language — the honest answer to "can Lua reach 60" is "Lua now reaches exactly what Python reaches".

**Bench now covers the whole drawing verb set** (v3: rectb/circb/tri/spr/spr_batch/map/sspr appended; the first six lines stay comparable with every earlier capture). Two interpreted outliers now on the record: `tri` 7.5ms/op (the span WALK is Python; the fill is already one C call) and `sspr` 36ms/op (the per-pixel correctness lane) — future C-kernel candidates if a cart ever leans on them.

**Methodology note** learned twice this session: cross-session Bench numbers swing up to 2× with session state (diag toggles, what else ran). A/B runs must be same-shape sessions — fresh boot, diag off, straight to Bench.

**Remaining on this issue** (why it stays open): the P4 half of "done when" — `p4_surface_sweep` re-sweep + `p4_clicks` transition re-measure with the scene conversion, next time that board is on the desk. The S3 has no dispatch column left to cut.

### nikola-j — 2026-10-03

Closing. The verb is in, and the conversions it was built for have landed:
- `fill_rects` on every canvas surface, with a `fill_spans` lane: `native/moy_gfx/modmoy_gfx.c`, `device/device_canvas.py` (a2d88f50).
- Chrome glyphs, the map grid and the scene tile palette were converted (7d35db3c, 01e09c73). The C draw gates landed on the T-Deck root canvas (7c5c8cfe). The pure-Python rect auto-gate was measured and reverted (c2eac2fb).
- Pinned by `tests/test_fill_rects.py`, `tests/test_chrome_glyphs.py` and `tests/test_map_tile_blit.py`.

The P4 half of "Done when", a re-run of `tools/p4_surface_sweep.py` / `tools/p4_clicks.py` after the conversions, was never recorded. That measurement belongs in #58.

---
_Generated by [Claude Code](https://claude.ai/code)_
