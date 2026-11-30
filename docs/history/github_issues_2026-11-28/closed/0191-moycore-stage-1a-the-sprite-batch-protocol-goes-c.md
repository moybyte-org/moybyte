# #191 — moycore stage 1a: the sprite-batch protocol goes C-side (begin_batch/flush_batch upcalls die for lua carts)

- **State:** CLOSED
- **Labels:** area:perf, area:carts, maturity:device
- **Author:** nikola-j
- **Created:** 2026-08-11
- **Updated:** 2026-08-11
- **Closed:** 2026-08-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/191

## Description

The first built increment of the moycore direction (`docs/moycore_plan_2026-08.md` §6 stage 1, the move the seam map named as the biggest one): **the sprite-batch protocol runs C-side for Lua carts** — the `begin_batch` upcall on every run break and the `flush_batch` upcall on every spr↔primitive interleave are gone. After #189 deleted per-verb draw dispatch, these were the most frequent remaining Python entries in a Lua cart's frame.

**What shipped (2026-08-11, branch `dev`):**

- **`DrawCtx.set_batch_src(sheet_pix, w, h, palt)`** (`modmoy_gfx.c`): registers the cart's INDEXED sheet + the canvas's palt table with the ctx (objects held, buffers read fresh each flush — a live paint edit is seen by the very next flush). Validated by the same `is_moy_sheet` gate `blit_batch` applies; `set_batch_src(None)` clears.
- **`moy_gfx_capi_flush_batch(ctx, token)`** (+ `moy_gfx_capi_batch_src`, both exported via `moy_gfx_capi.h`): the pending run flushed in pure C — the exact array-mode walk `blit_batch` performs (header reset FIRST per the re-entrancy rule, then libmoy `moy_spr` per quad, colour via the ctx's pal-resolved table, camera/clip from the state array). **Token-guarded**: a run stamped by another writer (Python chrome, the spr_gate) returns false and the caller upcalls — its sheet is whatever `canvas._batch_sheet` says, which only the Python flush knows.
- **`moy_lua`**: `l_spr`'s run break now flushes OUR pending run through the capi and stamps the header itself (three int16 writes); `l_draw`'s #63 order-rule flush goes through the same lane. Foreign-token runs keep the upcall (counted). New **`batch_stats()`** = `(n_flushes, n_sprites, us, n_upcall_falls)` — the liveness proof is flushes climbing with falls at 0.
- **`DeviceCanvas`**: a C-stamped run never set `_batch_sheet`, so `flush_batch` grew the `_lua_batch_sheet` fallback (token match → the cart sheet the glue registered). This is the lane a cart with NO interleaved primitives uses every frame — its one run is C-stamped, then frame-end `reset_state` flushes it from Python.
- **`moy_lua_glue`**: registers the batch source at bind time (after `bind_draw`, gated on the same conditions), un-registers at close; a failed cart load un-registers too. Tee/wasm decline exactly as before.

**Pinned by:** `tests/test_lua_draw_direct.py` grew a batch section on the unix dual-usermod build — Lua-lane runs (colorkey/scale breaks, flips, a lone sprite, a 100-sprite full-queue wrap, palt read live) byte-identical to the `blit_batch` lane, **zero upcalls asserted on the mock canvas**, the foreign-token fallback asserted to upcall exactly once. Full host suite green (2063 passed).

**On-glass (P4, 2026-08-11, /dev/ttyACM1):**

- **celeste fullscreen**: `batch_stats` 374 flushes / ~10k sprites over a 12s window with **n_upcall_falls = 0**, and the canvas's Python-side `_batch_flushes/_batch_sprites` **flat at (0,0) during play** — the upcall protocol is dead on the Lua lane. PERF identical to the same-night pre-change baseline: 58–61/61 fps, busy 6–7ms, render 1–2ms (the P4 was at cap; this was a liveness + no-regression gate, and the real fps target is the T-Deck).
- **sakura_lua**: the OTHER lane — one all-sprite run per frame, C-stamped, flushed by frame-end `reset_state` through the `_lua_batch_sheet` fallback (`py_batch` = 1 flush/120 sprites per frame), 59/59 fps. `draw_stats` all-zero is this cart's documented-normal (#189).
- **conformance**: all 8 core scenes pixel-identical against the spec goldens (both provisionals ok too) through the real kernels + the new C flush — sprites/tilemap/pal_palt are exactly the scenes that exercise it. The #156 on-glass pytest suite: 22 passed.

**Diag note:** the Python `_t_batch_us`/`_batch_flushes` counters no longer see a Lua cart's flushes, so DRAW2's `batch` bucket reads ~0 there — `moy_lua.batch_stats()` is where the C lane reports (a LUADRAW-style diag line for the T-Deck can join later if wanted).

**T-Deck:** same sources staged, image built to `dist/current` — owner flash + LUADRAW/batch_stats check pending. Expected: the ~65µs-class upcalls at every run break/interleave go to ~0; celeste's fps movement (if any) prices what the remaining MP slice is worth, which is exactly the M0 measurement the moycore plan wants.

## Comments (5)

### nikola-j — 2026-08-11

On-glass verification detail (P4, /dev/ttyACM1, 2026-08-11 night session):

**Pre-change baseline (same night, same board):** celeste fullscreen `PERF fps=60-61/61 busy=6-7ms render=1-2ms`, draw_stats ~7.6k direct fills/s, fb=0.

**Post-flash:** PERF identical (58-61/61, busy 6-7ms). `batch_stats` over a 12s window: flushes 129→503, sprites 3,483→13,581, **us=0 (prof off), upcall-falls=0**; `ws.canvas._batch_flushes/_batch_sprites` read **(0, 0) during play** — the Python protocol is not entered. sakura_lua: 59/59fps, `batch_stats` 0/0/0/0 with `py_batch` (1, 120)/frame — its single all-sprite run is C-stamped, then frame-end `reset_state` flushes it from Python through the `_lua_batch_sheet` fallback: both lanes of the new protocol proven on one roster.

**Conformance (served board, moy-spec run.py):** all 8 core scenes pixel-identical, both provisionals ok. **On-glass pytest (#156): 22 passed in 108s.** Host: `test_lua_draw_direct.py` batch section byte-identical across colorkey/scale breaks, flips, lone sprite, 100-sprite queue wrap, live palt, cam+clip — with zero upcalls asserted; full suite 2063 passed.

Reset-harness note for the next session: an RTS-pulse reset issued while a cart runs missed the boot banner 3 times in 5 tonight (pre-change baseline included, so not this change) — the pytest suite's one-reset-per-module discipline is the reliable shape; a per-cart-reset measure script is not.

T-Deck: image with these sources staged at `dist/current` — owner flash pending; `moy_lua.batch_stats()` over serial is the liveness probe there (expect flushes climbing, falls ~0, and DRAW2 `batch` reading ~0 for lua carts by design).

### nikola-j — 2026-08-11

Shipped, host-pinned and on-glass verified on the P4 (details in the thread). The T-Deck flash + the remaining stage-1 items continue under the moycore plan; ledger line added to #66.

### nikola-j — 2026-08-11

**Stage 1b, same night: sspr + tline go direct too** (the first two of the remaining-items list).

- `moy_gfx` exports `capi_sspr`/`capi_tline` — the same `moy_sspr`/`moy_tline` calls the MP verbs make, state from the ctx, sheet from `set_batch_src`, and a new **`DrawCtx.set_map_src(cells, mw, mh)`** registering the tilemap (validated at registration with the tline verb's own guards, read live like the sheet).
- `moy_lua` grew `DV_SSPR`/`DV_TLINE` in the bind table: the documented arities (sspr 6/8/9/10 with the MP verb's exact defaults; tline 8/9) go direct; odd forms, the 7-arg half-form, and unregistered sources fall back to the trampolines. The glue registers the tilemap beside the sheet, un-registers both at close.
- Pins: the unix driver grew sspr (plain/stretch/shrink/ck/flips/off-canvas) and tline (horizontal/diagonal/negative-u wrap/ck) scenes, each also under camera+clip — byte-identical to the kernel lane, zero upcalls asserted, and un-registering the map is asserted to drop tline (and only tline) back to its trampoline. Host suite 2063 passed.
- **On glass (P4):** conformance re-run all 8 core scenes pixel-identical, both provisional scenes ok — and those are the sspr/tline scenes, now through the direct lane: `provisional` ran with `draw_stats` **n_shape=3,388, n_fallback=0**; `provisional_tline` **n_shape=15,000, n_fallback=0**.
- Also hardened `tools/p4_conformance.py --serve` (found the painful way): an empty request (a connect-probe) no longer KeyErrors, and an error reply to a vanished client no longer takes the whole server down — the code's own comment finally matches the code.

`map()` deliberately NOT crossed: the device `map()` owns the Fold-2 cache; crossing it C-side would bypass the cache, so it needs its own design (noted in the plan). T-Deck image rebuilt with both stages at `dist/current`.

### nikola-j — 2026-08-11

**T-Deck on-glass verdict (owner flash, same night):** the lane works and costs nothing.

- Boot healthy on the first power-cycle, OTA marked valid, 36 carts from SD, lua runtime ON.
- Celeste gameplay: **fps 25–31 — the post-#190 band, unchanged**, render 15.3–16.3ms with **resid 13.9–14.9ms**: the interpreter floor, untouched exactly as the moycore plan's arithmetic predicted (stage 1 deletes upcalls, not VM time; the S3 fps question stays with the M0 levers and stage 2). LUADRAW fills+shapes flowing with fb=0; PUMP `fold=N` climbing every quiet frame.
- **The stage-1a signature on this board:** `BATCH flushes=2 sprites=197 maxrun=196` steady per frame — exactly the two *legitimate* Python-lane flushes (the still-trampolined `camera()`/`pal()` methods plus frame-end `reset_state`, resolving the C-stamped run through `_lua_batch_sheet`; the 196-tile run lands in one 1.3ms blit_batch). Crucially it is NOT one flush per spr↔primitive interleave — those ride the C lane now, which is what a dead registration would have shown.
- Confirmed instrumentation gap: `batch_stats` has no diag line, so the C-flush counters aren't directly readable on the RX-dead board — a LUADRAW-style `LUABATCH` line is the one-liner to add beside the next flash.
- The felt-spike class that remains is the MP-side GC (170–189ms collects at live ~790k mid-play) — stage 2's target, on schedule.

Both boards verified; stage 1a+1b closed on glass everywhere they can be.

### nikola-j — 2026-08-11

Two follow-ons landed the night after 1a/1b (`6fd3d29`, `87164a5`): (1) **the semantic trace harness** — the moycore plan's §4.2 pin — `tests/test_semantic_traces.py`: one scripted trace (input edges + line-faithful twin carts) down BOTH device cart paths under the unix dual-usermod build (real moy_lua + LuaCartRun glue + direct lanes vs the same make_api closures as a Python cart), comparing per-frame canvas hashes, btn/btnp/pmem logs, audio command order and the final pmem image; mutation-tested (camera drift, dropped pal() reset, btn-for-btnp, pmem wrap, audio order swap all caught). It gates every further stage-1 crossing. (2) **the p8 shim's flag-masked map() went C** (#66 M0 lever) via `__moy_map_masked`/`__moy_map_flags` over the ctx-registered map cells, riding the stage-1a batch protocol (shared `batch_append_quad`); the console's map() keeps its Python lane + Fold-2 cache. P4 on-glass: conformance 10/10, celeste at cap, 0 upcall-falls; the S3 re-measure (the M0 verdict) waits on the next T-Deck session. LUABATCH diag line added so the C lane is readable on the RX-dead board.
