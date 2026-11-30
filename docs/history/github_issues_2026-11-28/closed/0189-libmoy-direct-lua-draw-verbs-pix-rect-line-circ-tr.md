# #189 — libmoy-direct Lua draw verbs: pix/rect/line/circ/tri/print never touch Python (#67 tier 3)

- **State:** CLOSED
- **Labels:** area:perf, area:carts, maturity:device
- **Author:** nikola-j
- **Created:** 2026-08-10
- **Updated:** 2026-08-11
- **Closed:** 2026-08-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/189

## Description

The #67 bridge had two tiers: a C \`spr\` writing the batch array, and a generic trampoline for everything else — so every other draw verb paid Lua→MP marshalling + a Python closure + the canvas method per call. On the T-Deck that dispatch was the whole render residual for celeste (14–17ms of a 16–19ms render): the p8 shim's soft font alone is ~15 \`pix()\` upcalls per glyph. This was the ranked lever recorded in #188's tail.

**What shipped (2026-08-11, branch \`dev\`):**

- **\`moy_gfx\` exports a C draw API** (\`native/moy_gfx/moy_gfx_capi.h\`, definitions in \`modmoy_gfx.c\`): ctx probe/ready/batch-pending/canvas/prof/pump-due accessors plus pure-C draw calls (\`fill\`/\`rectb\`/\`line\`/\`circ\`/\`tri\`/\`print\`) that read the SAME DrawCtx the #155 draw gates read (camera/clip/pal/font/state array) and end in the same gate_fill/libmoy kernels — pixel identity with the shipped lanes by construction.
- **\`moy_lua.bind_draw(ctx)\`** swaps the registered trampolines for \`pix/rect/rectb/line/circ/circb/tri/trib/print\` with one shared lua_CFunction closed over (verb-kind, fallback-trampoline-idx). Hot shapes (exact arity, all numbers; string head for print) draw with ZERO Python; odd shapes (pix's 2-arg READ, nils, tables) fall back to the original trampoline, so semantics are unchanged. The #63 order rule crosses too: a pending sprite batch flushes (nlr-protected upcall) before any direct primitive, and the T-Deck root canvas's bounce pump stays fed via \`moy_gfx_capi_pump_due\`.
- **Layout-probed, wasm-safe:** the direct path compiles only where moy_gfx is staged BESIDE moy_lua (\`__has_include("../moy_gfx/moy_gfx_capi.h")\` — T-Deck \`ext_mod/\`, P4 \`.staged/\`, the unix test build). The wasm runner stages moy_lua alone → path compiles out, \`bind_draw\` absent-or-False, glue skips. The glue also declines the Tee (recorder bypass), same as the spr fast path.
- **\`moy_lua.draw_stats()\`**: (n_fill, n_shape, n_text, us_fill, us_shape, us_text, n_fallback) — counts always, µs under ST_PROF — the on-glass liveness proof.

**Verification:**

- **Host, real VM:** \`tests/test_lua_draw_direct.py\` drives a unix-port MicroPython with BOTH usermods (build recipe in the docstring; \`native/moy_lua/micropython.mk\` is new for this): a 16-case matrix (neg coords, off-canvas, zero/neg extents, floats, pal remap aliasing, degenerate tri, print incl. ignored legacy scale) × {identity, camera+tight-clip} — Lua-direct buffers **byte-identical** to the Python-lane buffers in every case; fallback + batch-flush ordering asserted. Wiring pinned by a grep test in \`test_micropython_spike.py\`.
- **P4 on glass (2026-08-11):** celeste fullscreen play world **62/62 fps**, PERF \`busy=10–11ms render=1–2ms\`, and \`draw_stats\` ticking ~8k direct fills/sec with **n_fallback=0** — the soft-font text all lands C-side. (The P4 was already near cap; it proves liveness + no regression.)
- **T-Deck:** the target of the lever (22–26fps no-skip after #188). Image builds; owner flash + measure pending — expectation is the 14–17ms residual collapsing toward kernel time + the remaining cold upcalls (camera/pal/map/btn).

**Not crossed (deliberate):** \`cls\`/\`camera\`/\`clip\`/\`pal\`/\`palt\`/\`map\`/\`sspr\`/\`tline\` stay trampolines — 1–20 calls/frame, and camera/clip/pal must keep the Python-side mirrors in sync (the state array is written by DeviceCanvas's cold paths). If a cart shows a hot pal() sandwich on glass, that's the next candidate, priced against the same draw_stats evidence.

## Comments (4)

### nikola-j — 2026-08-10

Second P4 on-glass data point, plus a reading gotcha worth recording: **sakura's Lua twin reports all-zero \`draw_stats\`** — correct, not a bind failure. That cart draws exclusively through \`spr\` (already the tier-1 C batch, counted in DRAW2's \`batch\`), so the direct verbs have no traffic. 49fps, matching its pre-change profile. Celeste is the cart with direct-verb traffic (soft font + p8 shim shapes): 62/62fps, ~8k direct fills/s, fb=0.

For the T-Deck (dead serial RX — no \`py\` probe there), the liveness proof now rides the diag stream: a **\`LUADRAW fill=n/ms shape=n/ms text=n/ms fb=n\`** line joins DRAW2/DRAW3 under perf capture, per interval, printed only when nonzero. All-zero buckets while a Lua cart draws shapes = bind_draw declined; zero on a pure-spr cart = normal (check DRAW2 batch first).

### nikola-j — 2026-08-10

**T-Deck on-glass verdict (owner flash, 2026-08-11): the lane works; the theory it was built on was half wrong.**

Liveness confirmed: \`LUADRAW fill≈48/frame shape≈5/frame fb=0\` during celeste gameplay, \`DRAW2 gated(fill=48 text=1)\` — every solid draw goes C-direct, zero fallbacks. Render dropped 16–19 → **14.5–16.6ms** (~2ms, consistent with ~50 upcalls killed at ~65µs). But fps stayed **23–25**, because DRAW3 now shows the truth the old attribution guessed at: \`named=1.4ms resid=13–15ms\` — **the residual was never mostly trampoline dispatch. It is the Lua VM executing celeste's \`_draw\` out of PSRAM.**

The LUAMEM census (same log): \`sram=46.8KB psram=125–232KB\` live (75–83% of the heap in PSRAM, oscillating ±100KB between 3s samples — heavy per-frame allocation churn through the Lua GC), \`denied\` climbing ~33KB/s **with the floor already at its post-boot 24KB** — internal SRAM is exhausted, so every hot allocation lands in the measured-2× regime. MEMX shows 119ms MP-side collects on top. The P4 ran the identical cart at 62fps render 1–2ms — big SRAM, fast core — which is exactly the delta a PSRAM-bound VM predicts.

So #188's ranked-lever list needs its correction recorded: **dispatch is done and was worth ~2ms; the next celeste/T-Deck lever is the Lua working set** — where the S3's internal SRAM went (what holds it at desktop-up + game canvas), whether the hot small-object classes (sc=25/11/8/2KB — stack segments + table nodes) can be pinned internal ahead of cold big ones, and whether the shim can stop celeste's per-frame table churn. The alloc census in \`moy_lua.alloc_stats\` was built for pricing exactly this.

(Diag nit, non-blocking: LUADRAW µs read 0.00 on a small-canvas cart — the promoted game canvas never syncs ST_PROF into the gate state array, so only counts carry. Worth a one-line fix beside the next flash.)

### nikola-j — 2026-08-10

**Correction to the comment above** (owner caught it): the "next lever is the Lua SRAM working set" conclusion re-proposed a lever the 2026-08-10 census session already ran and **falsified** — the SRAM diet moved celeste's internal share 9.2→43KB (including the hot ≤64B class) and fps/render did not move; the S3's 64KB dcache was absorbing the PSRAM latency all along (#66 ledger, census entry). Today's PSRAM/denied numbers are consistent with that entry, not new evidence against it.

So the measured chain for celeste/S3 now reads: dispatch **deleted** (this issue, ~2ms), residency **null** (census), residual = **interpreter instruction count at 240MHz**. Remaining levers in that class: an S3-specific A/B of the Lua VM at -O3 (the O2 pragma's regression verdict was measured on the P4; the S3 is the board where -O3 bought moy_gfx +40%, and per-board verdicts don't transfer), shim work diets, and the strategic dual-core/moycore tier. #66's body carries the corrected line.

### nikola-j — 2026-08-11

Shipped and measured on both boards (verdicts + the attribution correction in the thread); the residual chapter continues in #66's ledger and the moycore direction. Closing.
