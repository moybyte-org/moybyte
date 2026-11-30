# #192 — moycore: one engine under two languages -- the C play path (tracker)

- **State:** CLOSED
- **Labels:** tracker, area:perf, maturity:spec, area:carts
- **Author:** nikola-j
- **Created:** 2026-08-11
- **Updated:** 2026-10-10
- **Closed:** 2026-10-10
- **URL:** https://github.com/moybyte-org/moybyte/issues/192

## Description

**The direction doc is `docs/moycore_plan_2026-08.md` (v5, GRADUATED 2026-08-11)** -- the ONE document for the engine/runtime end state. This issue is its tracker: stage-level status lives here; the doc carries the decisions, the lane ledger, and the kill gates. It absorbed the docked-mode doctrine (that file moved to `docs/history/`) and supersedes `perf_native_gap_v1.md`'s lever roadmap as the strategic tier.

**One sentence:** the moment a LUA cart runs, the console hands raster + input + audio to one C core built from what we already vendor (libmoy raster + libmoy audio + vendored Lua 5.4 + a C frame loop), and takes them back when the run ends. MicroPython remains the SHELL and stops being the ENGINE.

## Stage status

- **M0 (measure first):** (b) cheap levers BUILT (`87164a5`: the p8 shim's flag-masked map() as one C call; prelude rnd/flr). **PENDING, both S3:** (a) the full-frame attribution (also the fps case's kill gate -- bytes AND milliseconds) and (c) the celeste re-read ("solid 30" = p50 >= 30, worst >= 28, >= 60s uncapped).
- **Stage 0 (host audio):** SHIPPED `ff69071` -- the Python twin synth is dead, the host binds vendored libmoy via ctypes, silence without a compiler (owner call, KISS). Parity suite re-pointed as the marshalling pin.
- **Stage 1 (C-only cart ABI):** 1a (batch protocol C-side) + 1b (sspr/tline direct) shipped earlier (#191); **the semantic trace harness is PAID** (`6fd3d29`, `tests/test_semantic_traces.py`) and every further crossing extends its vocabulary FIRST (the doc lists the known gaps). Remaining: cls, moy-cart map() (the Fold-2-cache constraint was dead configuration -- review finding), state-verb ownership, input snapshot, audio queue, the odd-shape decision (ships WITH a real odd-form A/B).
- **Stage 2 (moycore.tick, P4 first):** **SHIPPED.** `moycore.run_begin/exec/load/tick/register/view/close` over libmoy's vendored Lua binding; snapshot in, audio queue out, C-side pmem. On P4 glass: `moycore.active()` True under a conformance cart, on-glass suite 22/22, spec conformance 10/10. **The GC gate is NOT yet measured** -- that needs a board and a 60s celeste window, and it is the one number that says whether the build paid.
- **Stage 3 (S3):** **CODE SHIPPED, UNFLASHED.** The S3 stages moycore, injects the same chooser, links `usermod_moycore` into a full image; allocator is internal-SRAM-first (all-PSRAM measured ~2x slower on that board). Needs a hand on the hardware -- no BOOT button, the trackball IS GPIO0.
- **Stage 4 (wasm head):** **SHIPPED** 2026-08-12 -- the wasm rasterizes with the boards' own kernel, the page blits a framebuffer, the whole recording stack is deleted. The feasibility spike closed the §10 kill gate in the sunset's favour (libmoy via emcc ~500-1,000x `runtime/canvas.py` in-VM).
- **The browser's RUNTIME followed a day late (2026-08-13).** Stage 4 gave the wasm head the raster and left it on the OLD Lua runtime: `web_runner/build.sh` staged `moy_lua` and not `moycore`. Fixed -- all three tiers now run a Lua cart's frame inside libmoy.
- **Found while fixing it: moycore was running almost NO real cart, on any tier.** Every Lua seed calls `make_layer` or `image()` in `_init`; those are object-valued, no runtime marshals objects, so the trampoline returned nil, `_init` raised, the load failed and the run fell back -- with a printed decline on device and SILENTLY on the host. The object-verb glue moy_lua always had is now `runtime/lua_ext.py`, imported by all three runtimes. Per-cart evidence collected before this date stands only for spec-only carts.
- **Also fixed, upstream + vendored:** a console may have no sheet and no map (a brand-new project has neither) and libmoy's binding dereferenced both -- `function _draw() spr(0,0,0) end` in an empty cart segfaulted. On a board that is a reset with no message. The verbs degrade to empty now, per SPEC.md §10.

The §3.4 sync track (commit-shaped store sync for the wasm head) is independent of these stages and proceeds on its own schedule.

Numbers: #66 wins on conflict, always.

## Comments (20)

### nikola-j — 2026-08-11

**M0(c) — the S3 celeste re-read — LANDED** (owner play session 2026-08-12 night, dev firmware, PERF DIAG on, 57.5s / 20 PERF samples over the wire):

- **p50 = 30, worst = 27, steady gameplay 27–32** (baseline was 25–31).
- Against the gate (p50 ≥ 30 AND worst ≥ 28, ≥ 60s): **p50 lands exactly on the bar; the floor fails by one sample — and that sample contains a 192ms GC collect.** GC during play: 2 collects/57s at 192–195ms, live ~790k — the #191 spike class, unchanged.
- C lanes clean on the S3: LUADRAW ~15k direct fills/3s, fb=0; LUABATCH (the new TX-only meter) cflush 40–62/3s, spr ~1400–1700/3s, **upfall=0 in every window**.

**Reading per the doc's own frame:** the cheap levers bought ~+2fps (~2–3ms, consistent with the ≤4.5ms staleness note), which puts the steady-state render ON the 30fps cadence — and the thing that now breaks the floor is precisely the GC spike class, stage 2's qualitative target. So the fps case neither cleanly collapses nor cleanly survives: it NARROWS to 'delete the collects from play, keep ~30 solid'. The M0(a) attribution (deletable-vs-survives, bytes AND milliseconds) is the remaining pre-stage-2 step and now doubles as the spike-ownership question §4.1(c) asks. Numbers filed in #66.

### nikola-j — 2026-08-12

**M0(a) — the attribution — LANDED** (2026-08-12, variant carts by difference: floor / +input / +state, owner-run on glass; full table in #66). The verdict, in the plan's own terms:

- **Gate (a) fires: the deletable-by-moycore share is ~2–4ms, not the PREDICTED 4–8.** The v5 review's low-end prior was right. Composition: state-verb trampolines ~1.5–3ms (measured price 0.55ms/call at celeste-shim rates — the pal() reset pair dominates), input-verb crossings **~0.0** (measured: 12 upcalls/frame are invisible; #107 already paid this), orchestration/wrapper slivers ≤1ms. Everything else in the 33.3ms frame is VM (~12.5–14), presentation (~10.2 composite+chrome+flush), or loop-side work that survives by §7 scope.
- **Gate (c) sharpens: the floor cart (zero upcalls) still collects** — every ~33s, 115ms, ~9KB/s churn — so 15–30% of celeste's churn is shell-owned and 'collects → ~0 during play' is NOT reachable as written. Honest stage-2 GC claim: cadence stretches ~3–6x, cost per collect (~190ms, live-set-bound) survives, a run-start collect can push a 60s window to zero collects but a 3-minute session still pays 1–2.
- **The fps case post-M0 in one line: stage 1's remaining crossings buy ~+2–3fps steady (low-30s vs the current straddle-at-30) and stage 2 makes the spikes 3–6x rarer but not gone.** That is the whole engine-side prize; the M0 chapter is closed except one cell — the 2x floor absolute (variants are 2x-patched, host-verified, staged for the next time the board is home).

Stage 2's go/no-go now rests on whether low-30s-plus-rarer-spikes justifies the build against the §4.2 maintainability case — an owner call, with all the numbers finally on the table.

### nikola-j — 2026-08-12

**2026-08-12: the §3.2 die-now sunset wave SHIPPED (`06506ab`), and the stage-4 feasibility spike REPORTED (`e5267e9`) — plan doc at v6.**

**Sunset:** the streaming web view is gone — device (`device_webview.py`, the `moy_webserver` frame push, TeeCanvas, stream mode, the Settings WEB VIEW row) and host (`tools/web_console.py` + deploy recipe) both. `moy_webserver.py` survives stripped to the socket/HTTP/WS transport core with `handle_http`/`on_text`/`send_text` seams for the §3.4 sync RPC; both boards stop freezing `web_view.py`/`web_view_page.py`. Absence pinned by `tests/test_streaming_sunset.py`; the recorder/surface/delta behavior pins moved to `tests/test_web_recording.py` + `tests/webharness.py`. Two plan corrections recorded: **SurfaceDelta/WsClientState move to the stage-4 wave** (web_boot constructs both), and the atlas/defspr + diet map/settiles wire lanes are now producer-less (die at stage 4). **The XIAO Zero port is orphaned** (its only output path was the stream) — open owner call, tree untouched.

**Stage-4 spike (MEASURED, `experiments/wasm_shell_raster/`):** `runtime/canvas.py` in the shipped dist wasm VM at 1024×600 = desk repaint 37ms / editor 49ms (marginal); vendored libmoy via emcc = 0.04–0.1ms + 0.42ms present (~500–1,000×). The §10 kill-gate is CLOSED in the sunset's favor; stage 4's raster is **moy_gfx-in-wasm**, and the honest cost note is that dispatch, not pixels, becomes the binding's budget (like the P4).

**Stage-1 ledger update from the pal attribution (`a791c33`, `experiments/state_verb_cost/`):** the state-verb trampoline crossing measures **0.07µs/call** — ~1% of a pal() call; the cost was the BODY (the 64-entry gate-palette rebuild), now fixed in place and property-pinned (`tests/test_gate_pal_sync.py`). The camera/clip/pal ownership flip therefore **loses its fps case** and survives only as part of stage 1/2's wholesale trampoline deletion; the input-snapshot region was already measured worthless by M0(a). Details in the #66 comment.

### nikola-j — 2026-08-12

**Owner directive (2026-08-12 late) — plan at v7 (`71bde53`): zero duplication; everything that can be moycore is moycore.**

Stage 2 is **GO on §4.2 grounds alone** (the fps case is measured nil after `a791c33` and that's fine — de-duplication is the point). Execution order, each rung deleting a parallel implementation: **stage 4** (wasm re-raster; deletes the recording stack, completes the sunset) → **stage-1 completion** (remaining crossings, each behind a trace-vocabulary extension) → **stages 2–3** (`moycore.tick`, P4 then S3) → **host embeds the VM** (lupa dies, LUA_32BITS parity closes) → **host raster binds libmoy** (new scope; reverses v6's two-rasters end state, goldens re-point at the binding).

Two calls closed with it: §3.3's blocks→Lua is **declined** — blocks keep graduating to Python, and `make_api` is the ONE deliberate duplication in the end state, pinned by the semantic traces. Perf guardrails written into §3.5: boards keep the 565 libmoy build (the indexed A/B is settled, not reopened), presentation stays per-board (fold/PPA/bounce untouched), SRAM-first alloc + O2 pins carry; a measured regression stops the ladder at that rung.

### nikola-j — 2026-08-12

## Rung 1 done: stage 4 shipped, the streaming sunset is complete

The wasm head rasterizes. `moy_gfx` + vendored libmoy compile into the browser
build as a usermod, the page blits a finished RGB565 framebuffer, and the
recording stack is deleted — `runtime/web_view.py`, `runtime/web_view_page.py`,
the recorder, `CommandCanvas`, `RecordingLayer`, `ServedState`, `SurfaceDelta`,
`WsClientState`, the wire protocol and the page's JS replayer. That completes
the §3.2 sunset, which had deferred exactly this until the head could draw for
itself.

**The structural result is bigger than "one more raster went native": there is
no new canvas class.** The browser runs `device_canvas.DeviceCanvas` — the
boards' own file, staged verbatim — over ~100 lines of glue
(`firmware/web_runner/web_canvas.py`). That works because DeviceCanvas talks to
a compositor *interface* (`size`/`framebuffer`/`back_buffer`/`gfx`) rather than
to a panel, and every board-specific lever (SRAM-bounce pump, DPI ping-pong,
GDMA copies, PPA, PSRAM pooling) already sits behind a `getattr` probe that
finds nothing in a browser. Three architectures, one raster, one set of
conformance goldens. The handheld tier is now literally the T-Deck's
arrangement and the desktop tier the P4's.

### Measured (node, 1024×600 desktop tier, paints verified not assumed)

| | |
|---|---|
| full desk repaint | **0.18ms** median (p90 0.29) — the stage-4 spike priced interpreted `canvas.py` at **37ms** |
| Lua game frame | 0.39ms |
| worker's framebuffer copy out of the wasm heap | 0.31ms |
| page's 565→RGBA expansion | 1.2ms |

So the **present** is now the expensive half of the frame and the console is
nearly free — the inversion the spike predicted ("dispatch, not pixels"). End
to end in real headless Chrome driving the shipped page: **a locked 60fps**,
worker step 0.5ms mean, sustained, with the transferable ping-pong holding.

Lua carts also got the native batch lane for the first time in a browser: the
old CommandCanvas had no `_batch_arr`, so `LuaCartRun` fell back to a Python
`spr` closure per sprite. `brick_siege_lua` now reports 180 C-flushes / 643
quads with **0 upcall-falls**.

### Also deleted

The whole `/assets` **pixel** payload — palette, font, sheet, tilemap, images
and every shelf cover — together with the 360–560ms `json.dumps`, the memo, the
incremental "ship only what this client lacks" diff and the page's re-request
latch that existed to manage it. `assets_json` is metadata now. Frames are
self-contained again, so the per-surface delta, the keyframe verb and the
dropped-frame resync go too. The Zero's streaming backend (un-runnable since
the die-now wave) went with them.

Survived on their own terms: `runtime/web_input.py` (the browser event decode —
transport-shaped, not raster-shaped, and the §3.4 sync RPC speaks it) and
`web_view_ws.py`.

### Three build traps, fixed at the source

Each would have bitten the next non-IDF build, and two are the sort that fail
far from their cause:

* `moy_audio`'s `s_frames_pyrender` was declared inside `#if MOY_AUDIO_HAVE_IDF`
  but incremented by `mod_render` — the path every host/unix/wasm build takes.
  A compile error latent since the tempo hunt added it; nobody had rebuilt the
  runner since.
* `moy_gfx` carried a dead `static inline moy_gfx_put`, unreferenced since the
  libmoy crossing. gcc does not warn for unused `static inline`; clang does, and
  `-Werror` makes it fatal. Deleted rather than suppressed.
* The webassembly port appends its own `-Wall` **after** py.mk folds in
  `CFLAGS_USERMOD`, so a usermod cannot silence `-Wunknown-pragmas` by itself.
  And in reverse: `EXPORTED_RUNTIME_METHODS_EXTRA` is set with `+=`, so passing
  it on the make command line *replaces* the port's list — which silently
  unexported `getValue` and killed the VM's own JS wrapper at boot.

### Pins

`tests/test_streaming_sunset.py` gained the stage-4 absences (both modules gone,
no recorder class anywhere in `runtime/`) plus, for the first time, the positive
claim: the runner build compiles `native/moy_gfx`, stages the boards'
`device_canvas.py`, and pixels leave the VM by address.
`test_web_worker_protocol.py` pins the framebuffer transport end to end
(`fb_addr` → `HEAPU8` → transfer → `fbret`) and that the resync protocol is
gone. Host suite green (1943 passed). Board safety verified rather than
asserted: the P4 rebuilt with the C changes, flashed, and passed the on-glass
suite 22/22.

`docs/surface_model_v1.md` is LOCKED, so its web annex retires by an explicit
versioned amendment (new §13, doc now v1.2): §5.4 and §6 retired, Phases B/D
closed, §1–§4 and §5.1–§5.3 untouched.

### One deliberate survivor

`runtime/surface.py` and `wm_windowed`'s `if not self._recording: return` guards
are now unreachable — nothing sets `_recording` — and were kept anyway, because
that registry is the surface model's Phase A/C groundwork for the *raster*
tiers. What died is its recording driver, not the model. Recorded in §13 so the
next reader finds the reason rather than an unexplained dead branch; wiring it
on raster, or deleting it, is Phase C's call with evidence.

Next rung: **stage-1 completion** (cls, the moy-cart `map()`, the camera/clip/pal
ownership flip, the audio queue, the odd-shape decision) — each behind a
trace-vocabulary extension first, per §4.2.

### nikola-j — 2026-08-12

**Follow-up in the same session — a stale MEASURED claim, found by finishing the harnesses.**

Rebasing `hoverperf.mjs` off the deleted replayer meant re-running it, which
invalidated `docs/ui_widgets_2026-08.md`'s W1 baseline. Struck and re-measured
on the same harness and machine (console half = `step_frame_json`; the present
is a fixed ~1.5ms heap-copy + 565→RGBA pass now, so there is no page column and
no bytes/frame at all):

| frame class | 2026-08-04 (recording tier) | 2026-08-12 (raster) |
|---|---|---|
| desk, forced-dirty (hover-flip class) | 1.92ms + 1.01ms replay, 380 B | **0.37ms** (p95 0.36) |
| editor code tab | 5.29ms + 2.66ms, 15.1 KB | **2.61ms** (p95 2.92) |
| editor sprites | 3.58ms + 2.66ms, 9.9 KB | **1.00ms** (p95 0.94) |
| editor map | 14.55ms (p95 22.0) + 3.18ms, **67.4 KB** | **2.63ms** (p95 3.01) |

The map tab was the alarming row that motivated the hover overlay; it is now
unremarkable. Most of what it measured was JSON serialization and command
dispatch, not drawing — which is the same lesson stage 4 taught everywhere
else.

**So the W1 gate is re-scoped, not met.** The overlay was justified by a cost
that has largely evaporated on the wasm tier. Whether it is still worth
building has to be settled on the **S3**, where a full editor repaint is a real
frame budget and no JSON was ever involved. Recorded in the doc so nobody
builds it against numbers that no longer describe the machine.

`harness.mjs` (the runner's CI gate) also flipped its assertion: it used to
require the /assets payload to carry a 64-entry palette and a font, and now
requires those to be **absent**. The whole 24-cart roster runs 0.06–0.39 ms/f
in the browser build.

### nikola-j — 2026-08-12

## Rung 2/3: the ladder re-sequenced on a finding, and stage 2's core is running

**The finding.** Before crossing the next verb I looked at what moy-spec's
libmoy actually contains, and `src/moy_lua.c` is a complete Lua binding of the
spec verb table: **all 38 verbs as C functions**, including every one stage 1
had left (`cls`, `map`, `camera`, `clip`, `pal`, `palt`, `btn`, `btnp`, `pmem`,
`time`, `sfx`, `music`, `mget`/`mset`, `touch`, `key`/`keyp`, `textmode`,
`quit`, `cfg`, `rnd`, `flr`), with the same argument shapes moybyte uses
because SPEC.md is where both got them. Beside it `moy.h` exports
`moy_lua_open`/`init`/`update`/`draw` — which *is* `moycore.tick`, error text
and all. And it fits without adaptation: `moy_console` is
`{canvas, sheet, map, host, rng}`, the canvas's `pix` is caller-owned with an
RGB565 mode, and `moy_host` is a callback table whose NULL entries are defined
as conforming no-ops.

So crossing those verbs into moybyte's own `moy_lua` would have meant writing a
**second C implementation of code that already exists upstream, then deleting
it at stage 2** — the exact duplication the directive exists to end, committed
twice. They are absorbed into stage 2 instead. Plan v9 records the
re-sequencing; what stage 1 still owes is the trace-vocabulary extension (stage
2 moves every verb at once, so the biggest crossing in the plan must not land
against the thinnest pin) and the superset decision.

**The superset decision, settled with a census** rather than in the abstract:
across every Lua cart in the tree, the only verbs outside libmoy's table are
`view` (a flag, 2 uses) and layers/images (**one** cart — sakura_lua, the
Python twin kept for A/B — at one blit per frame, not one per sprite). So they
stay Python-side; a second console in C to serve one cart would trade this
module's deletion for a smaller duplication.

## Stage 2's core is built and verified

`native/moycore`: libmoy's binding vendored, plus the host half —
- the canvas is the DeviceCanvas framebuffer itself, no copy;
- input/time/pointer arrive through a **snapshot array** the loop refreshes;
- audio goes out through a **command queue** drained after the tick;
- pmem is a C array with a dirty flag (the shape #66 already deferred to).

`tests/test_moycore_loop.py` pins it on the unix dual-usermod build:

```
START None
F 0 None 122 0 [0, 0, 0, 0]
F 1 None 176 1 [0, 3, -1, 0]      <- btnp LEFT reached the cart as sfx(3)
F 2 None 226 1 [0, 5, 2, 0]       <- btn A  reached it as sfx(5, 2)
F 3 None 276 0 [0, 5, 2, 0]
PMEM True 45                      <- 41 from _init + one per frame, dirty
ERR bad:1: boom                   <- text, with the line crash-to-code needs
```

The rising pixel counts are the liveness assertion: a canvas wired to the wrong
buffer, or a `_draw` that never ran, both give a flat sequence. (The first cart
I wrote against it produced four identical hashes and looked broken — it was
drawing `map()` over its own `print()`. The test asserts counts, not hashes,
because of it.)

`modules/moycore_glue.py` is the Python half, including a `supports()` source
scan that routes superset carts back to `LuaCartRun`.

**What is NOT done, stated plainly: nothing calls it.** `Player` still takes the
`LuaCartRun` path on both boards, and no glass has run a moycore frame. The
next steps are the trace-vocabulary extension, wiring `Player` behind a flag,
and the P4 measurement — in that order, because the rule is vocabulary first.

Two build hazards the module documents for whoever meets them next: the
vendored binding trips `-Wdouble-promotion`/`-Wfloat-conversion` because
`LUA_32BITS` makes `lua_Number` a float (deliberately), and neither the
vendored file nor the build fragment can silence them — hence a wrapper TU with
pragmas, the same shape `moy_gfx`'s `libmoy_kernels.c` uses. And moycore
compiles neither the raster nor a VM: the binary already has moy_gfx's libmoy
and moy_lua's Lua 5.4, and a second copy of either is a duplicate-symbol error.

### nikola-j — 2026-08-12

## Rungs 4 and 5: both host bindings built and proven

Neither needed hardware, so both are done to the same standard as the rest —
built, pinned, and checked against an oracle rather than a review.

**Rung 5 — the host raster binds libmoy.** `runtime/raster_binding.py` compiles
the vendored canvas/sprite/data sources plus a shim into a hash-cached `.so`
and loads it with ctypes (the shape `audio_binding.py` already uses for the
synth). Built **indexed**, without `MOY_PIXEL_RGB565`, which is what makes the
eventual swap cheap: a libmoy pixel is then one byte holding a palette index —
byte-for-byte what `Canvas.buf` already is — so the C draws into the bytearray
Python owns, with no conversion layer and no change for any existing reader of
`.buf`.

The claim is checkable before anything is swapped:
`tests/test_host_raster_binding.py` replays the spec's own recorded traces
through the binding and hashes them against the **same goldens
`test_spec_conformance.py` holds the Python raster to** — **all 10 scenes
pixel-identical**, provisional 3D included. It reuses that module's replayer
verbatim rather than writing a second one, which would have been the same
duplication in miniature.

**Rung 4 — the host embeds the boards' Lua.** `runtime/lua_binding.py` compiles
libmoy's binding over the **same vendored Lua 5.4, `LUA_32BITS` and all**, so
CPython runs the program the boards run rather than lupa's 64-bit-double one —
the standing parity hole the plan records. `moyhost_lua.c` is deliberately
`modmoycore.c` with the MicroPython removed: same console, same
snapshot-in/queue-out callbacks.

Pinned by `tests/test_host_lua_binding.py`: load + `_init`, four frames whose
canvas tracks the cart's own counter, a snapshot input edge arriving as
`sfx(3)` then `sfx(5, 2)` in queue order, pmem at 41+4 dirty, and
`cart:1: boom` on error — text with its line, which is what crash-to-code
needs. The SPEC.md 4.1 sandbox is checked as a *ceiling* rather than as a
registration list, by probing each excluded stdlib: they aren't compiled in, so
there's no reachable implementation to re-expose by accident.

### Ladder status

| rung | state |
|---|---|
| 1 — stage 4, wasm head re-rasters | **done**, verified in browser + on-glass conformance 10/10 |
| 2 — stage-1 completion | **done** (re-sequenced on the libmoy finding; vocabulary extended + mutation-tested; superset settled by census) |
| 3 — stages 2–3 | **core done + pinned**; glue written; *not wired, no glass* |
| 4 — host embeds the VM | **binding done + pinned**; swap (host_app → this, lupa out of `[dev,sim]`) remains |
| 5 — host raster binds libmoy | **binding done + pinned 10/10**; swap (canvas.py's verbs delegate) remains |

What is left is three swaps and their hardware verification: `Player` → moycore
on the P4 then the S3, `host_app` → the Lua binding, and `canvas.py`'s verbs →
the raster binding. Each now has a passing oracle behind it, which is the
difference between a mechanical change and a leap.

Host suite 1959 passed.

### nikola-j — 2026-08-12

## The ladder is walked

All five rungs are now executed, not just founded. The one thing outstanding is
stage 3 — the S3 swap — which is a board that cannot be flashed unattended
rather than work left undone.

**Rung 3 / stage 2 — moycore runs a cart on P4 glass.** The image carries
`native/moycore` (staged beside `moy_gfx` and `moy_lua`, whose raster and VM it
borrows rather than duplicates), and `run_desktop` injects a chooser. Verified
on the board: `moycore.active()` reads **True** under a running conformance
cart, `supports()` answers True for a spec-only source and False for one
calling `draw_layer`, and the on-glass suite passes **22/22** with the new
image.

**Rung 5 — `canvas.py`'s verbs delegate to libmoy.** Nine verbs (`rect`,
`rectb`, `line`, `circ`, `circb`, `tri`, `trib`, `print`, `sspr`, `tline`) now
run the C, drawing into the same bytearray `Canvas.buf` always was. Conformance
goldens unchanged; the suite runs ~15s faster. Python stays authoritative for
camera/clip/pal/palt and pushes downstream — one authority with a copy, which
is the device's shipped `_gate_state` shape. Three verbs stay Python for stated
reasons: `cls` (a "surface" here is the viewport, #155), `print` at
`font_scale > 1` (glyph-block scaling libmoy has no notion of), and
`spr(Image)` (the superset question).

### Two gate bugs, both of which shipped green

Worth recording because they are the same failure wearing different masks, and
because the second is a MicroPython trap that will catch someone again:

1. The routing gate's first version scanned for superset verb names as plain
   substrings — `table.insert`, a variable named `col`, the letters "net"
   inside an identifier — and disqualified **every cart in the tree**. The new
   path existed and nothing took it.
2. The fix used a regex with a **negative lookbehind**. CPython supports it;
   **MicroPython's `re` does not**. So `supports()` *raised* on the board, every
   cart fell back to the old runtime, and the only symptom was
   `moycore.active()` being False while everything looked healthy.

Both gates are hand scans now, host and device, and the device twin carries the
history in its comment so nobody reaches for `re` a third time. The lesson is
in the tests: assert that something actually *arrives*, per cart, by name.

### What is left of the whole plan

* **The S3 swap (stage 3)** — same change as the P4, at the bench: no BOOT
  button (the trackball is GPIO0) and dead CDC RX under the desktop.
* **§9's superset question** — where `make_layer`/`view`/scenes live now that
  libmoy owns the spec table. It is what keeps lupa in `[dev,sim]` and
  `spr(Image)` on the Python raster, and it is a product call about the cart
  API rather than an implementation detail.

Host suite 1963 passed; P4 on-glass 22/22; conformance 10/10 both through the
Python raster and through the binding.

### nikola-j — 2026-08-12

## Stage 3: the S3's code is in, built and linked

The last rung. The T-Deck now stages `native/moycore` into `ext_mod` beside
`moy_lua` (skipped on the `MOYBYTE_NO_LUA` A/B build, where there is no VM to
bind) and injects the same per-cart chooser the P4 got. `usermod_moycore`
appears in the S3 build's module list and the full flash image is written.

Its presentation is untouched by design, which is why the S3 went second:
moycore renders the cart canvas and the #190 flush-bounce fold synthesizes its
bands from that buffer exactly as before — it is the same buffer.

**One real change came with it.** moycore's allocator was plain `realloc`,
which on this board means PSRAM — and `moy_lua` measured the all-PSRAM version
making the S3's whole `_update` about **twice as slow**, because the VM's hot
working set is latency-bound and the S3's PSRAM is a 120MHz OCT bus. It is now
internal-SRAM-first with the same 48KB headroom floor and PSRAM fallback,
probed by `__has_include` so host/unix/wasm still compile down to `realloc`.
Shipping the S3 without that would have been shipping a known 2× regression.

**What is left in the entire plan: flashing this and watching it.** The T-Deck
has no BOOT button — the trackball click *is* GPIO0, held while powering on —
so the board cannot enter the ROM loader unattended. The check is the one the
P4 already passed: `moycore.active()` True under a running Lua cart, then the
cart roster for fps and the fold.

Ladder: rungs 1, 2, 4, 5 complete; rung 3 complete on the P4 and code-complete
on the S3. Host suite 1963, P4 on-glass 22/22, conformance 10/10 through both
rasters.

### nikola-j — 2026-08-12

## §9's last ladder question is closed: layers stay Python-side

The plan asked for this one to be decided "with the trace harness in hand", so
here is the evidence rather than a preference.

**Pressure is one cart.** Across every Lua cart in the tree (`bench_lua`,
`brick_siege_lua`, `ray_lua`, `sakura_lua`, celeste), exactly **one** calls
`make_layer`/`draw_layer`/`image` — `sakura_lua`, which exists as the
line-faithful A/B twin of the Python cart. The other superset users are `view()`
(a flag, two carts) and `background()`.

**The shape is per-FRAME, not per-sprite.** A layer costs one allocation at
`_init` and one window-copy per frame. What moycore deletes is the *hundreds*
of per-sprite and per-primitive crossings; a `draw_layer` upcall is one. So C
layers would buy the smallest crossing on the board.

**And the cost is a second console.** moybyte's layers aren't bare index
buffers — each is a full canvas with the whole verb table bound to it
(`_Layer._VERBS`). Building that inside moycore trades the duplication this
project exists to delete for a smaller one, in service of one cart.

**Decision: the compat shim.** A cart using the superset runs on the trampoline
registry; the split is a source gate on both runtimes. Two consequences are now
deliberate rather than pending: **lupa stays in `[dev,sim]`** as the host's
superset runtime, and **`spr(Image)` stays on the Python raster**.

**What would reopen it,** in falsifiable form: a Lua cart that makes layers
per-frame-*hot* — `draw_layer` inside a sprite loop, or many layers composited
per frame — moves this from one upcall to many, and the measurement decides it
then, not the design.

With that, **nothing in §9 gates the ladder.** What survives there belongs to
the §3.4 sync RPC, which the plan already scopes as an independent track, plus
one measurement waiting on the same S3 glass that stage 3's flash is.

### Final state

All five rungs walked. Rung 3 is verified on P4 glass and code-complete on the
S3 (`usermod_moycore` linked into a full flash image, allocator moved to
internal-SRAM-first because all-PSRAM is a measured ~2× regression there). The
single outstanding action in the whole plan is **putting that image on the
T-Deck**, which needs a hand on the hardware — no BOOT button, the trackball
*is* GPIO0 — and the board is not currently connected (the only serial device
present is the P4's CH343).

Host suite 1963, P4 on-glass 22/22, conformance 10/10 through both rasters.

### nikola-j — 2026-08-13

**2026-08-13: the browser joins the one runtime — and the reason that mattered less than it looked.**

Two findings, and the second is the one worth reading.

**The browser was never on moycore.** Stage 4 gave the wasm head the boards' raster and left it on the old Lua runtime — `web_runner/build.sh` staged `moy_lua` and not `moycore`, `web_boot` injected the old factory. So the tier most likely to be somebody's first Moybyte ran a different engine from the two that had been audited. It stages the usermod now (no wasm variant needed: the fragment compiles only `modmoycore.c` + libmoy's binding and reaches the raster and the VM through its staged siblings; the board allocator is `__has_include`-guarded to `realloc`) and wires the boards' chooser verbatim. +25KB wasm. sakura_lua / brick_siege_lua / ray_lua all report `moycore.active()` True and screenshot correctly; the shipped page boots in real Chrome.

**On every tier, moycore was running almost no real cart.** Every Lua seed calls `make_layer` or `image()` in `_init`. Those are OBJECT-valued, and no runtime here marshals objects — moy_lua passes scalars, moycore scalars and tuples, the host binding ints and one string. So the registered trampoline handed the cart `nil`, `_init` raised, `load` failed, and `_make_lua` fell back: on device with a printed decline nobody was reading, on the host silently. On the host it was worse than a fallback — `HL_MAX_IARGS` was 4 and `__layer_spr` takes seven, so colorkey/scale/flip were dropped and the resulting TypeError read as nil.

The fix is not new code: it is the int-handle glue moy_lua has had since #67, promoted to `runtime/lua_ext.py` and imported by all three runtimes. One prelude, one registry, staged like any shared console module. moycore grew `exec()` for the chunk — the prelude must run after `register` and before the cart, which is the window `load()` closes — and the host binding grew the same.

**What both findings have in common: the gate said yes and nothing asked the carts.** `test_host_moycore_route` asked `moycore_supports()`, which was right. The new pin launches every Lua SEED through the real shell and asserts the run's TYPE, because a fallback is a successful start. Device side, `test_moycore_loop` now executes the real `lua_ext.py` under MicroPython.

**And a crash that predates all of it, fixed upstream and vendored.** `moy_console` holds sheet and map by POINTER; a brand-new project has neither; libmoy's Lua binding dereferenced both. `function _draw() spr(0, 0, 0) end` in an empty cart segfaulted the process — on a board, a reset with no message, from the two lines a beginner types first. The verbs degrade to empty now (SPEC.md §10's rule for anything the host did not supply): no sheet reads as empty tiles, no map as empty cells, `mget` answers −1 exactly as it does off the edge of a real map. moy-spec `f4cb45d`, `ext_test` covers it.

**Status.** Host + browser verified. **Both boards unflashed** — the P4's image predates these fixes and the T-Deck has never had one. `LuaCartRun` stays deliberately: a fallback that ran every real cart until today has not earned deletion on two of three tiers. The GC measurement stage 2 exists for is still unmade, and needs a board.

### nikola-j — 2026-08-13

**2026-08-13 (later): the second Lua runtime is deleted — but not before three gaps and an upstream bug.**

Owner call: on an unpushed branch the fallback protects nobody, so remove it. Auditing what removal would COST turned out to be the valuable part — moycore was not equivalent, in three ways that would each have read on glass as "moycore made the cart slower" with nothing pointing at a cause.

1. **The p8 shim's masked map walk.** `__moy_map_masked`/`__moy_map_flags` have been in the old runtime since #66 M0 — 4.5ms of celeste's S3 render, measured by difference — and moycore had neither, so a ported p8 cart fell back to the shim's Lua cell loop. The shim probes both by name and nil-guards them, which is exactly why nothing complained. Ported, and simpler there: no batch protocol, a cell is a call to the same `moy_spr` the cart's own `spr()` reaches.
2. **The SRAM floor knob.** `run_desktop` drops the Lua allocator's internal-SRAM headroom 48→24KB once the boot-time internal claims are taken. It called `moy_lua.set_sram_floor`; moycore had no such name, so a moycore cart kept the 48KB floor — which the #66 census showed leaves celeste ~9KB internal on this board's 269KB heap, i.e. ~97% PSRAM, the measured-2× regime the whole SRAM-first policy exists to avoid. Knob ported, `run_desktop` now sets it on both by name, and the allocator grew the four-number census (live per region / peak / floor-denied) that would have made it visible. LUAMEM prints whichever runtime holds the cart.
3. **`rnd` was not seeded.** libmoy's xorshift32 treats `con->rng == 0` as a fixed constant, and moycore left it zero — so every run of every cart drew the *identical* sequence. Invisible under the old runtime, whose prelude shadowed `rnd` with Lua's per-state `math.random`. Verified before and after: 3 runs, one value; then 4 runs, 4 values. SPEC.md §9 fixes rnd's range and explicitly not its sequence, so this is a host quality choice.

**The upstream bug: `camera` returns nothing.** Found by pointing the semantic trace harness at moycore — which is what it was built for, and the first time its Lua side has been anything other than a registry sharing the Python closures. moybyte's `camera` returns the PREVIOUS offset (so does TIC-80's, so does PICO-8's); libmoy's returned nil, so `local px, py = camera(x, y)` … `camera(px, py)` parked the camera at the origin. SPEC.md §6 documented the effect and not the return. Fixed in the binding and the table (moy-spec `896c197`), re-vendored. The harness now passes: twin Python/Lua carts, identical canvas hashes, observation logs, audio order and pmem.

**Then the deletion: −1,907 lines net.** `LuaCartRun`, `moy_lua_glue.py`, `modmoy_lua.c` entire — the trampoline registry, the #189 `bind_draw` family and its byte-parity suite, the `spr_gate` batch protocol and token, the draw/batch counters. `native/moy_lua/` is the vendored VM and nothing else; `import moy_lua` is meant to fail. Every tier constructs `MoycoreRun` directly.

One design change fell out: the registration list **inverted**. It was an allow list of moybyte's superset, which silently dropped anything nobody added — the harness's own `trace()` was the one that surfaced it. It is a DENY list now (the names libmoy owns — SPEC.md's table, versioned by spec revision — plus the four that can't be registered for their own reasons). What is stable and enumerable is the spec's side.

**Built for all three targets**, which is the verification available without glass: T-Deck full Xtensa image, P4 RISC-V image, wasm. Two traps that only appear when a module *disappears*, both worth knowing: the generated module table is cached per build dir, so the first build after this needs `genhdr/moduledefs.*` removed or it fails as `undefined reference to mp_module_moy_lua` — reads like a code error, is a stale header. And `esp_ptr_internal` arrives transitively through `esp_heap_caps.h` on the S3 but not on the P4, so the census probe needed its own `__has_include` *and* its own `#include`; the S3 built fine with the bug in it.

Still: **both boards unflashed**, and the GC measurement stage 2 exists for is still unmade.

### nikola-j — 2026-08-13

**2026-08-13, P4 ON GLASS: the deletion build is verified, and the GC claim finally has a number.**

Flashed `2e17d50` — the build with no second Lua runtime in it at all, so nothing could have quietly taken a cart instead. `moycore.active()` True and `type(ws.player._lua).__name__` == `MoycoreRun` for every cart below.

- **On-glass suite 22/22.** **Spec conformance 10/10** (8 core scenes pixel-identical + both provisional), through moy-spec's own `conformance/run.py --player` against the board — worth re-running because this wave changed the raster's Lua binding twice (the NULL sheet/map guards and `camera`'s return).
- **Per-cart, 12s windows, uncapped:** Celeste Classic 62.0 (worst 60), Brick Siege Lua 62.0 (59), Ray Lua 59.5 (58), Bullet Storm 51.0 (50), Sakura Lua 50.0 (47).
- **The stage-2 claim, measured: a 60.1s celeste window produced ZERO hitches.** 30 PERF samples, fps 58–62, busy 4–6ms, logic 1–2ms; `HITCH_MS` is 80 and nothing crossed it. Against what the stage was sold on — the S3's ~190ms collects every ~6s and the P4's own #107 metronome at 160–200ms every ~6s — the spike class did not merely get rarer, it did not appear. **One board, one cart:** the P4 is the friendly case and the S3 is the board the claim was written about, and it is still unflashed.
- **The allocator census** (`moycore.alloc_stats()`, new this wave) over that window: live SRAM 203,435 → 202,213 B, live PSRAM 85,393 → 14,248 B, peak 288,828 → 321,288, floor-denied 3,847 → 34,390. First direct evidence the SRAM-first policy takes, rather than an inference from fps. `set_sram_floor(24)` answers 24 on glass.
- **The ported p8 helpers are live in celeste's own VM:** asking the running state for `__moy_map_masked` and `__moy_map_flags` returns both present. That is #66 M0's 4.5ms surviving the runtime swap — which it did not until this wave.

Numbers filed in #66's body.

**One thing found and it is NOT a moycore defect:** `moycore.view()` reads None for celeste, because the on-device cart carries `local P8_VH = 128` and its own line is `if view ~= nil and P8_VH < 128 then view(128, P8_VH) end`. That is the missing `--zoom` at port time — the incident CLAUDE.md already warns about, shipped to this board's flash. The mechanism is fine: executing `view(128, 120)` in the live VM records it and `moycore.view()` reads back `(128, 120)`. Fix is a regeneration with `moy port … --zoom`, not a code change. (`ports/celeste.moy` is CC BY-NC-SA and gitignored on both repos, so that is an owner-side step.)

Remaining: the T-Deck, which needs a hand on the trackball.

### nikola-j — 2026-08-13

**2026-08-13: the celeste `view` finding resolved — it was a stale cart, and now there is a tool.**

Follow-up to the on-glass report above. The board's `/moy/carts/celeste.moy` carried `local P8_VH = 128`, so its own guard `if view ~= nil and P8_VH < 128` never fired and it played letterboxed at 1x instead of composited at 2x.

**The local `ports/celeste.moy` was already correct** (`P8_VH = 120`, generated with `--zoom`), so this was never a regeneration — it was a copy nobody had a tool for. Hashing all five files across the three copies showed only `main.lua` differing, and all three differing from each other: local `ae975d…`, the board's `celeste.moy` `35495d…` (stale), and a second on-board cart `celeste_native.moy` `0263…` (zoomed, but an older generation). Two carts both titled "Celeste Classic"; `run Celeste Classic` matched the stale one by list order, which is why it was the one measured.

**`tools/p4_push_cart.py`** now does this properly. The P4 has no SD card, so anything not seeded from the build reaches `/moy/carts` by hand — and the record of how the last one got there was lost with the session that did it, which is the whole reason a wrong cart could sit on the board unexplained. It hash-skips files already current (cheap re-runs, resumable transfers), writes through a `.new` and renames only on a hash match, ~20s per 40KB. Four things it gets right, each of which cost an attempt: `pyexec` stages its own snippet in `ws._up` so helpers must be defined *before* the payload goes there; `open(p,'wb').write(d)` returns the byte count and leaves the file unflushed (it reported 43,658 written and read back **empty**); a list comprehension inside the device's eval env does not resolve names the way it does locally; and a half-written `main.lua` is a cart that will not load. No T-Deck equivalent is possible — that board's USB-CDC RX is dead under the desktop; it takes carts by SD.

**Re-measured on the corrected cart:** `moycore.view()` = `(128, 120)` and it reaches `ws.input.game_view` — so the `view` chain from libmoy's recording through `_sync_view` to the WM is verified end to end on glass, which was previously only pinned by a host test. **The correct 2× composite costs nothing measurable:** 60.1s window, again **zero hitches**, fps min/med/max 58/61/62, busy 6ms, logic 2ms. The allocator census is even more one-sided on this run — live SRAM 199,205 B against **104 B** of PSRAM.

Both windows are recorded in #66 rather than only the better one, since the first is what the per-cart fps table was taken under.

Left alone deliberately: the duplicate `celeste_native.moy`. It is a second "Celeste Classic" in the launcher with an older `main.lua`, and deleting a cart off the owner's board is the owner's call.

### nikola-j — 2026-08-13

**Correction to the on-glass report above: the P4 numbers did NOT improve, and the GC framing was wrong.**

Asked plainly whether the numbers got better, and checking them against the recorded baseline rather than against expectation:

**fps is unchanged.** #67's P4 baseline (2026-07-14, same cart, same scene, PERF DIAG on) has Sakura Lua at **50 fps**. Today, on moycore: **50.0**. The rest of the roster was already at the 60 cap post-#159, so there was no headroom to win.

**The zero-hitches window is the status quo holding, not a gain.** I set it against the P4's #107 metronome (160–200ms every ~6s) — but #107 was fixed in July by the marshalling diet, and #67's own P4 table already records Sakura Lua's spikes as *"none (0 HITCH lines, ~90s total)"*. The spike class was already absent for Lua carts on this board before moycore existed. What the 60.1s window actually shows is that moving the entire frame into C did not reintroduce it. Worth knowing; not the claim I made. **The S3 is where that spike class lives** (~190ms every ~6s), and it is unflashed.

**One apparent regression that isn't.** Sakura Lua reads `logic 8` today against #67's "logic 4ms flat" — but under moycore `update()` runs `_update` AND `_draw` in C, so `render` reads 0 and `logic` absorbs the whole cart frame. Different quantity. **The DRAWBRK logic/render split is now meaningless for a Lua cart** and should be relabelled or resplit; filing that as a real follow-up rather than leaving the diag quietly misleading.

**Where the prize was always supposed to be:** M0(a) measured the deletable slice at 2–4ms of a 33ms frame and predicted ~+2–3fps on the **S3**; the same lever measured null on the P4 (dispatch-bound vs compute-bound). And this plan's stage-2 go/no-go rests on §4.2 maintainability, which is what it delivered: one engine instead of two, −1,907 lines, the browser joined, and three defects that were silently costing performance *on the moycore path* (the p8 map walk's 4.5ms, the SRAM floor's ~97%-PSRAM regime, unseeded `rnd`). Those are S3-shaped wins and remain unverified.

#66's body is corrected in place.

### nikola-j — 2026-08-13

**2026-08-13: the T-Deck is flashed, and the S3 is where the numbers actually moved.**

Both boards now run moycore. Celeste on the S3, owner play, PERF DIAG on, frameskip off, 19 PERF samples over 54s:

| | 2026-08-12 baseline (M0(c)) | today | |
|---|---|---|---|
| fps p50 | 30 | **43** | +43% |
| worst | 27 | **39** | +44% |
| GC in play | 2/57s @ 192–195ms | 1/54s @ 149ms | |

**M0(c)'s gate passes.** Its bar was "p50 ≥ 30 AND worst ≥ 28"; last month's verdict was *"p50 lands exactly on the bar; the floor fails by one sample — and that sample contains a 192ms GC collect."* The floor is now 39.

This closes the question I answered wrongly earlier today. Asked whether the numbers improve, I checked the P4 — found them unchanged, correctly — and concluded the prize was the S3's and unmeasured. It was, and it is ~+43%. The delta is the whole moycore wave rather than stage 2 alone: the baseline build had 1a/1b but no moycore on this board, and today's image also carries the three same-day fixes, two of which are S3-shaped (the p8 map walk's 4.5ms, which moycore did not have, and the SRAM floor knob).

**Frame split:** cart = 4.56ms (logic 1.54 + render 3.02), audio 0.34, **chrome = 10.17ms** — chrome is 2.2× the entire cart, and `CHROMEBRK other` alone (~7.6ms) is bigger than the whole game. That is the S3's biggest remaining lever, and it is not the cart, the raster or the VM.

**`tick_split` earned itself within hours.** Both `logic` and `render` read non-zero; without this morning's fix the window would have shown `logic ≈ 4.6, render = 0` and looked like logic doubling against every July baseline.

**The structural limit is now internal SRAM**, not the engine: `int=23/15k` (23KB free, 15KB largest), so the Lua heap is 48.8KB SRAM against 110–265KB PSRAM with `denied` reaching 53,837. At desktop-up there was 91KB free, so the 24KB floor took what it could and stopped — the knob works, the board is out of memory. Finding internal SRAM elsewhere in the console is worth more than further engine work here.

Numbers and the caveats (diag-caused hitches, surviving 30–39ms `_update` spikes that are neither GC nor diag) are in #66's body.

### nikola-j — 2026-08-13

## 2026-08-14 — §6.10 closed, and the de-duplication it came from had shipped a control bug

**§6.10 is done and the answer flipped sign.** `spr_batch`/`rect_batch`/`spans` are deleted from both `make_api`s, `docs/moy_cart_api.md`, the blocks reserved list, and the `moy-api.lua` stubs (which had been declaring `rect_batch`/`spans` to Lua carts that could never call them). Measured on P4 glass rather than argued: `160 × rect()` = 1,135µs against 1,659µs for pack-the-buffer + one `fill_rects` — **the plain loop is ~0.53ms faster**, because the 364µs kernel costs less than the 1,325µs of Python array stores a cart needs to reach it. The verbs weren't worth ≤1ms; for the raycaster that motivated them they were negative.

Ray Test and Ray Lua now render **0 differing pixels over 45 frames** — one program in two languages, comparable by construction rather than by remembering. Brick Siege's Python side took its Lua twin's plain `spr()` loop (and lost a per-frame list of ~40 tuples with it), and Bench's `sprb` scene is gone, which was the one row the Lua twin could never have.

**The bug.** Looking at whether the two `InputState` classes could be unified turned up a live regression from this tracker's own work: `4058625` made moycore's snapshot pack button bits in `InputState.BUTTONS` order, which reads as exactly the de-duplication §3.5 asks for and is not — there are two InputState classes and their BUTTONS differ in **order** as well as in length. libmoy reads the mask against its `moy_button` enum, so on both boards every Lua cart got its d-pad rotated a quarter turn (press UP → cart reads LEFT) and `run` wired to a bit libmoy never looks at. Nothing in the tree noticed: no crash, the conformance goldens replay verb traces and never touch input, fps is unchanged because the cart does the same work in the wrong direction, and `test_semantic_traces` — the nearest net — builds the *host* InputState, the one tier where the order was right.

Worth recording as a lesson for §3.5 specifically: **a de-duplication is only safe when the two things are the same thing.** A bit order is a property of the protocol, so it now lives in `lua_ext.MOY_BUTTONS` beside the rest of the runtime glue, and `button_masks(order)` takes it as a *required* argument — four hand-written copies collapse into one, and the failure mode of forgetting becomes a `TypeError` rather than silently-wrong input. `tests/test_moy_button_order.py` parses the enum out of `moy.h` (a restatement would be a fifth copy that agrees by construction on exactly the day upstream changes) and checks both classes behaviourally.

Two follow-ons in the same family:
- `test_semantic_traces` put `modules/` **ahead** of the directory it stages fresh sources into, so it silently ran the previous build's staged `lua_ext`/`input`/`moy_font`. A change to `runtime/` could be green there and different on a board — the one thing that file exists to rule out. Fixed.
- The next trace-vocabulary extension should cover **input mapping**, not just draw/audio/pmem order: this class of bug is invisible to a frame hash by construction.

Also landed: the DRAWBRK/CHROMEBRK brackets go microsecond and gain a `stk` bucket, so the plan's "chrome is 2.2× the entire cart" figure needs re-measuring on the S3 before it is treated as a target — details in #66.

### nikola-j — 2026-08-27

The direction and the record are separate documents now (`58cb017`, branch `shell-carve`).

- **`docs/moycore_direction.md`** — 163 lines, the living half: the semantic-trace vocabulary contract (`tests/test_semantic_traces.py` is the pin, what "extend the vocabulary FIRST" means operationally, and the CURRENT gap list re-derived from the file — `key`/`keyp`, `touch`/`mouse`, `textmode`/`quit`/`view`, `btn(name, p)`, scenes/tables/texts, the exit-time state read-back, non-draw-lane liveness guards), the decisions that outlive the stages with their dates and hashes, the three open rows, and the one kill gate that survives.
- **`docs/history/moycore_plan_2026-08.md`** — the full 1,273-line record, unedited. The M0 arithmetic, the §6.10 batching chapter, the superseded premises kept for their reasoning, and every dated snapshot stay there.

This issue stays the tracker; the slim doc is what it points at for direction, the archive for the record.

Three things the extraction found stale in the plan and corrected in the slim doc, each verified against the tree:

1. **§9's layers/images decision shipped with its consequence reversed.** `lua_host.moycore_supports()` answers True for every cart and `moycore_glue`'s `supports()` is gone — the superset registers on top of libmoy's table as trampolines, and `make_layer`/`draw_layer`/`image` ride int handles. The plan's "a source gate routes superset carts to the old runtime" has described a tree that does not exist since 2026-08-13.
2. **The pin's "no teeth in bare CI" caveat is closed.** `tests/unix_mp.py` fails under `CI`/`MOYBYTE_REQUIRE_UNIX_MP` and the workflow builds the dual-usermod binary every push (2026-08-17).
3. **The screenshot verb is DROPPED** (owner, 2026-08-25) — CLAUDE.md still called it "the recorded open question" and now says so correctly.

check_docs clean; `make test` 3,388 passed / 52 skipped, unmoved.

### nikola-j — 2026-10-10

## Closed against `docs/kernel_cartpath_2026-10.md` (sprint 4 of #224)

The C play path this tracker asked for is the kernel's Player now. A Lua or compiled cart runs on `native/moy_play` (the Player, the tick model, the runtime map), over `moycore_run.c`, with no Python in the frame. A VM-free game is the kernel loop's foreground on boards whose compositor gives it one. A compiled cart too big for the VM-up heap runs with the VM stopped. Status and numbers are on #224.

Rows from this tracker's body, and where they stand:

- **Stages 0–4** shipped (see the comments above).
- **M0(c) and the GC window** were closed on 2026-08-12 and 2026-08-13 (`docs/moycore_direction.md` §5).
- **The open rows** live in `docs/moycore_direction.md` §4: the exit-time state read-back, the sync-collision UX, and the S3 chrome re-measure (#66).

**This tracker's measurements, taken again on the C path** (branch s4end, d5f0f775, 2026-10-10). Celeste Classic, 60 s, PERF DIAG on, WiFi off, capped at its manifest's 30. Its 128×128 canvas is one the kernel's present does not compose, so the console's frame drives the same C Player. The run's books show only CONSOLE crossings: APP, DRIVER, SERVICE and REFUSED are all 0.

| board | fps median / worst (`perf`, 60 s) | collections in 60 s (PERF `gc=`, 30 samples) | draw/flush/logic/render/chrome ms |
|---|---|---|---|
| Waveshare P4 | 30.0 / 29 | 0 in all 30 samples | 5/0/0/2/2 |
| T-Deck | 30.0 / 28 | 0 in all 30 samples | 9/0/1/4/4 |

Run's verdict on both boards: `runtime lua, vm_free True, why free`. The stop was `lever` on the P4 and `front` on the T-Deck (the canvas is not the panel's).
