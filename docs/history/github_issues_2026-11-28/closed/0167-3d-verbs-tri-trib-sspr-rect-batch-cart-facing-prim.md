# #167 — 3D verbs: tri/trib/sspr/rect_batch — cart-facing primitives for software 3D

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:carts, build:device
- **Author:** nikola-j
- **Created:** 2026-07-27
- **Updated:** 2026-09-20
- **Closed:** 2026-09-20
- **URL:** https://github.com/moybyte-org/moybyte/issues/167

## Description

## Why

Software 3D — raycasters, flat-shaded polygons, Mode-7-ish floors — is a whole game class the cart API currently cannot express at any speed. `pix()` per pixel from a script is dead on arrival at 320×240 (76,800 pixels), so a cart has no route to it.

Two drivers landed at once:

1. **The cross-console cart spec** being drafted with the other ESP32 console projects (Pocketbyte, PURR OS). A game developer in that Discord has a 3D engine and games he wants to port, and asked what the device can do. Right now the honest answer is "not this".
2. **#163** — the native span-batch verb (`moy_gfx.fill_rects` over packed int16 quads) — was filed today for the editor-tab dispatch cost. It is *also* exactly the primitive a raycaster needs. The 3D work rides a lever we already want.

The design rule that makes it feasible: **geometry in Lua, pixels in C.** A raycaster that does its DDA in Lua and hands the console a few hundred spans in one call is a different animal from one that draws pixel by pixel.

Budget sketch from existing measurements (estimates, not measurements of this workload): 320 columns × ~10–20 DDA steps ≈ 5k Lua iterations, and the #6 spike ran sakura's whole physics in 2.69ms — so geometry is low single-digit ms. The fill is at worst a full screen, and Brick Siege's whole render (map + sprites) measures 5.8–7.3ms on the S3. It plausibly fits 33ms with room; half-width rendering halves it again. **Nobody has measured it — that is what this issue is for.**

## Verbs

Cart-facing, host == device, both `runtime/canvas.py` and `device_canvas.py`:

| verb | notes |
|---|---|
| `tri(x1, y1, x2, y2, x3, y3, c)` | filled triangle. Naming follows the existing `rect`/`rectb`, `circ`/`circb` convention (filled = base name) and matches TIC-80 |
| `trib(x1, y1, x2, y2, x3, y3, c)` | triangle outline — three `line()` calls |
| `rect_batch(items)` | N filled rects in one call. **Already exists** as `Canvas.fill_rects` / `DeviceCanvas.fill_rects` (#163) with a native lane; this is purely exposing it to carts |
| `sspr(sx, sy, sw, sh, dx, dy, dw, dh, colorkey, flip)` | stretch a sheet **pixel** region to an arbitrary destination rect. Non-integer scale, unlike `spr`. The textured-wall-slice verb — also generally useful for non-integer sprite scaling |

## Implementation notes

- **`tri` rasterizes to packed spans and emits ONE `fill_rects` call**, not N `rect` calls — on device that is a single MP→C crossing per triangle, which is the entire point. A dedicated `moy_gfx.tri` scanline kernel is the better end state (no span array to build), but riding `fill_rects` gets a correct, measurable version first without new C.
- **`sspr` wants a native kernel.** A pure-Python stretch is per-destination-pixel — each pixel is a different texel — and will be far too slow on device. Python stays as the host path and the no-`moy_gfx` fallback (the pattern every other verb already follows); the C kernel is what makes textured 3D real.
- **The Lua bridge needs no C change** — verified: `device_api.LuaCartRun` registers verbs by iterating the `make_api` namespace through the generic `moy_lua.register` trampoline. New verbs reach Lua carts automatically.
- Wire into both `make_api`s (`runtime/host_app.py`, `modules/device_api.py`) and `_Layer._VERBS` so layers speak them too.
- The P4 stages `device_canvas`/`device_api` from the T-Deck modules tree, so one edit covers both boards.

**The stride trap, already measured in #163:** narrow spans across a wide stride are the expensive case — the map grid's 22.4ms of kernel time was a 13.4ms byte floor plus ~8ms of pure penalty for writing 28px strips across a 2048-byte stride, and the finding was that "the win is fewer AND WIDER spans, contiguity as much as call count." A raycaster's 1px-wide vertical columns are the worst possible case of exactly that: every pixel lands in a different cache line. A `fill_rects` kernel serving 3D wants to gather columns into cache-sized blocks, or render into a column-major scratch and transpose once. **This is what decides whether the demo lands at 8ms or 40ms.**

## Demo cart (the measurement)

A **Lua** raycaster in `system_carts/` (Lua is the game tier as of the #67 decision), **flat-shaded** for the first cut — solid color per column with distance/side shading — so the whole 3D view is one `rect_batch` call per frame.

Flat-shaded first is a staging choice, not a build constraint: it isolates the one question worth answering before any texture work, which is **can the S3 do software 3D at 320×240/30fps once the pixels are batched?** If the batched fill alone doesn't fit the budget, texturing is moot. A `tri` mode (spinning flat-shaded solid) in the same cart exercises the other verb. Textured mode follows once `sspr` has its kernel.

Measure on both boards; numbers go to #66 (S3) / #58 (P4) per the ledger convention, not into this issue.

## Scope

- [ ] `tri` / `trib` — host + device
- [ ] `rect_batch` — expose the existing `fill_rects` to carts
- [ ] `sspr` — host + device Python path
- [ ] Wire both `make_api`s + `_Layer._VERBS`
- [ ] Golden-frame parity tests (host vs device path, the existing `test_device_canvas_parity.py` pattern)
- [ ] Lua demo cart, flat-shaded raycaster + `tri` mode
- [x] Measure on glass, both boards — **the only step gated on hardware** *(2026-08-07, see comment)*
- [ ] `moy_gfx.sspr` native kernel (stretch blit), stride-aware
- [ ] `moy_gfx.tri` native scanline kernel, if the `fill_rects` version measures dispatch-bound
- [x] Docs: `docs/moy_cart_api.md` drawing section *(2026-08-07, `77eebd2`)*

Deliberately **not** in scope: direct framebuffer/VRAM access. TIC-80 exposes raw VRAM, which makes any effect possible and makes the pixel format part of the cart contract — a cart then writes to *that* framebuffer rather than *a* framebuffer, and the host loses the freedom to render at a different depth or byte order. That is exactly the portability the indexed-canvas contract exists to protect. The cost of holding the line: effects whose *logic* is per-pixel (plasma, fire, tunnels) stay out of reach for carts.

Follow-on if the numbers justify it: `textri` (affine textured triangle, TIC-80's shape) as a declared cart-API extension, plus the `sspr` native kernel.

Related: #163 (the span-batch lever this rides), #67 (Lua as the game tier), #66 / #58 (where the measurements land), #77 (per-board kernel verdicts don't transfer — the `-O3` lesson).

## Comments (8)

### nikola-j — 2026-07-27

## Phase 1 on glass (P4, 2026-07-28): software 3D hits 30fps, and the fill is ~4% of the frame

Verbs shipped (host + device, 1815 host tests green): `tri` / `trib` / `rect_batch` / `sspr`, plus **`spans(n)`** — an addition the plan missed. The native `fill_rects` gate calls `mp_get_buffer_raise`, so a plain list raises, and carts have no imports; `spans(n)` hands a cart a reusable int16 buffer it refills by index, which also keeps the frame allocation-free.

Demo cart: `system_carts/ray_test.moy` — flat-shaded raycaster, whole 3D view in ONE `rect_batch` per frame, plus a `tri` mode (spinning tetrahedron). No trig: turning rotates the basis vectors by a fixed angle.

### Numbers (P4, 320×240, `py`-driven bench, gc.collect before each, 15 iterations, interleaved)

| rays | `_cast` (Python DDA + pack) | `_draw` (full frame) | `rect_batch` (native fill) |
|---|---|---|---|
| 320 (step 1) | 42.7ms | 47.1ms | 1.35ms |
| **160 (step 2, default)** | **18.4ms** | **20.9ms** | **0.99ms** |
| 80 (step 4) | 9.2ms | 10.8ms | 0.71ms |

- `tri` mode (4 faces + cls): **13.7ms**
- Shipping fps at 160 rays, **diag OFF: 29.9fps**. Diag ON: 26–28fps (`busy` 36–38ms, `logic=0` because the DDA lives in `_draw`, so it all lands in `render`).

### The result that matters

**The fill is not the cost — the interpreter is.** At the default 160 rays the frame is 20.9ms, of which the native span batch is **0.99ms (≈4%)** and the Python ray march is 18.4ms (≈88%). `_cast` scales dead-linear with ray count (~0.115ms/ray); the fill barely moves (0.71 → 1.35ms across a 4× ray range, since total wall pixels are roughly constant).

So the design rule this issue was built on — *geometry in the script, pixels in C* — is confirmed, and the batching half is doing its job so well it has stopped mattering. **Everything left is script-side.**

Two consequences:

1. **This is the strongest case yet for the Lua tier (#67).** A cart that is 88% interpreter is exactly the logic-bound class #67 measures at ~4× on this board. That would put the geometry near ~5ms and the whole frame under 10ms — 60fps software 3D, with texturing budget to spare. The Lua path needs the bridge work below first.
2. **`moy_gfx.tri` is now worth building.** 13.7ms for four triangles is `tri_spans` running as a Python scanline loop, not pixels — the same shape as the raycaster. The `fill_rects` version was the right first cut (it proved the verb without new C), and the native kernel is the obvious follow-up.

### Blocker found for Lua carts

`lua_to_mp` accepts only nil/bool/number/string and errors on a table, so **`rect_batch(spans)` cannot be called from a Lua cart today.** The generic `moy_lua.register` trampoline still means verbs *register* automatically — that part of the plan held — but a table argument needs a C marshalling path like `l_spr`'s. Until then the 3D verbs are Python-cart-only, which is backwards given the #67 game-tier decision. This is now the gating item for the Lua-3D story.

### Not measured

**No S3 numbers.** The T-Deck image is built and waiting but the board was not connected. Per #77 the per-board verdicts do not transfer — the S3 is compute-bound where the P4 is dispatch-bound — so the S3 could land meaningfully different in either direction. That measurement is still owed, and it is the one the cross-console spec conversation actually hinges on.

`sspr` is implemented but unexercised on glass: it is per-destination-pixel until it gets a kernel, so the demo deliberately stays flat-shaded.

### Side effect worth knowing

Building the T-Deck target surfaced that its app image has outgrown the 4MB OTA slot — a pre-existing failure on master, unrelated to this work (measured contribution here: ~11KB). Details and the partition bump in the separate image-size issue.

### nikola-j — 2026-07-28

## S3 on glass (2026-07-28): the full frame decomposition, and a native-gate defect found along the way

`ray_test.moy` grew a `bench` knob that runs one part of the frame at a time, so the T-Deck frame is now accounted for with nothing left over. All numbers 320×240, 160 rays, PERF DIAG on.

| bench | what runs | `render` |
|---|---|---|
| 1 | ray march only, nothing drawn | **30.0ms** |
| 2 | background only (two wide rects) | **5.7ms** |
| 3 | background, ceiling via `cls` instead | 7.4ms |
| 0 | everything | **45.5ms** (19fps) |

Subtracting: DDA **30ms** + background **5.7** + text 0.45 leaves **~9.3ms for the wall spans**.

### Three findings

**1. `fill_rects` was never native on the T-Deck root canvas — a live #163 defect.**

`_install_draw_gates` returns early when `_pump` is set (the SRAM-bounce flush pump, #66), which is exactly the T-Deck root canvas. So `DrawCtx.fill_rects` was unreachable there and `DeviceCanvas.fill_rects` took its fallback: **one interpreter `rect()` per span**. The batch #163 exists to provide has been silently absent on that board for every caller, the editor's map grid and blocks outline included.

Fixed with `moy_gfx.fill_spans` — the same standalone shape as `circ`/`line`, taking buffer/camera/clip as plain args so it works gated or not. On glass the cart's fill bucket went **10.5ms → 0.03ms** and `render` 66 → 45.5ms (13 → 19fps). The 20ms saved against 10.5ms of bucket is because the per-span Python call overhead was charged to `render`, outside the bucket.

**The editor is the bigger prize here.** The map tab issues ~960 fills per frame through this same path. If 160 spans cost ~20ms of dispatch, that is worth re-measuring against #163's targets now the lane exists.

**2. Narrow vertical spans cost ~4× per pixel — in C, not just in dispatch.**

The walls are ~30,000 pixels for ~9.3ms ≈ **300ns/px**, against ~74ns/px for the wide background rects. Both go through native kernels now, so this is not dispatch: it is 2px-wide strips walking a 640-byte stride, one cache line per pixel.

This is #163's own finding ("fewer AND WIDER spans, contiguity as much as call count") surviving translation into C. It also killed an intuitive cart optimisation: emitting ceiling/wall/floor as three spans per column so every pixel is painted exactly once *measured 2× worse* than overdrawing with two wide rects (render 66 → 137ms). **Overdraw is cheaper than a cache miss here.** Recorded in the cart header so it is not re-attempted.

Consequences: wider columns win twice (`ray_step 4` halves the rays *and* doubles span width), and a transposed render buffer — raycast column-major, transpose once — becomes a serious idea rather than premature cleverness.

**3. `cls` is not a faster fill path.** Per pixel it is marginally quicker than `fill_rect` (64 vs 74ns), but it clears the whole canvas, so `cls`+floor paints 115,200 px against two rects' 76,800 and loses overall. No win available; `fill_rect` is fine.

### Corrections to my earlier numbers in this thread

- The P4 comment's "the fill is ~4% of the frame, everything left is script-side" is **P4-only**. On the S3 the fill was never native, so that reading did not transfer.
- I attributed ~15ms to the background fill by subtracting bench from full. Measured, it is **5.7ms**; the missing time was the wall spans (finding 2). Inference from a delta, corrected by measurement.

### nikola-j — 2026-07-28

## Lua vs Python on the SAME arithmetic: 1.9× (S3, 2026-07-28)

The #67 S3 parity result (sakura: Lua 5.1–6.0ms vs auto-native Python 5.5–5.9ms) does **not** generalise to arithmetic-heavy carts, and I wrongly leaned on it here. Sakura's per-frame logic is dominated by API calls — 120 petal updates plus 120 `spr()` calls that cost the same in either runtime. A raycaster is the opposite: a tight float loop with zero API calls until the end.

`ray_lua.moy` is a line-faithful twin of `ray_test.moy`, **bit-identical over 40 frames** in two configs (host harness, same pattern as the sakura A/B). Both carts have a `bench` mode that runs the ray march and draws nothing, so the comparison is pure VM throughput on identical geometry.

**S3, 320×240, 160 rays, bench 1 (no drawing):**

| | `render` | fps |
|---|---|---|
| Python (auto-native, `native=1`) | **30.0ms** | 24 |
| Lua (`native=0`) | **15.8ms** | 35–36 |

**Lua is ~1.9× faster on the ray march.** The residual asymmetry favours Lua slightly (Python still writes 5 span slots per column, Lua just skips its `rect`), so call it a solid 1.8×.

### Why the full-frame numbers looked identical

Full frames: Python 45.5ms, Lua 45.3ms — a wash, which is what made me doubt the result until the bench split it apart:

- Python 45.5 = 30 DDA + 5.7 background + **~9.3 batched walls**
- Lua 45.3 = 15.8 DDA + 5.7 background + **~14.5ms of 160 un-batched `rect()` upcalls**

Lua's VM advantage was exactly cancelled by a handicap Python does not carry.

### The blocker this makes urgent

**A Lua cart cannot call `rect_batch`.** `lua_to_mp` marshals only nil/bool/number/string and errors on a table, so there is no way to hand the span buffer across. Verb *registration* is automatic via the generic `moy_lua.register` trampoline — that part of the plan held — but table arguments need a C path like `l_spr`'s, ideally a `span()` accumulator writing int16 quads into a shared array on the C side, mirroring the spr_gate protocol exactly.

**Projected once that lands:** 15.8 DDA + 5.7 background + 9.3 walls + 0.5 text ≈ **31ms → ~32fps** at full res, and ~12ms → past 60 at `low_res` (`view(160,120)`: half the rays, a quarter of the pixels). Both levers compound.

So the #67 game-tier decision is right for this cart class, and the marshalling work is what unlocks it.

### nikola-j — 2026-07-28

## col_batch measured and REJECTED, and two of my earlier numbers were wrong (S3, 2026-07-28)

`ray_test` grew a **self-A/B bench mode** (`bench 4`) after two runs of eyeballing fps produced nothing: it parks the camera, computes the spans ONCE, then alternates `rect_batch` and `col_batch` every 40 frames and prints both averages. Both modes therefore paint byte-identical spans in one run — no config toggling (config.json survives a re-seed, so a newly-added key silently keeps its default), no scene variance (wall pixel count depends on where the player stands), no reliance on PERF fields that go stale.

### Result: row-major loses

| | ms/call |
|---|---|
| `rect_batch` (span-major) | **3.6** |
| `col_batch` (row-major) | **5.6** |
| ratio | **0.6×** |

`col_batch` is **56% slower**. The kernel's O(rows × n) membership scan — 240 rows × 160 spans ≈ 38,400 tests — costs more than the cache locality it buys, against `rect_batch`'s 160 iterations of a tight inner fill.

**Recommendation: delete `col_batch`** — the `moy_gfx.fill_cols` kernel, `DeviceCanvas.fill_cols`, `Canvas.fill_cols`, the recorder forwards, the cart verb and the spec section. Open question 1 of the spec's §6.1 is answered: no.

### Two corrections to my earlier comments in this thread

**1. The walls are ~3.6ms, not ~9.3ms.** I derived 9.3 by subtracting the bench-1 and bench-2 phases out of the full frame. Measured directly, `rect_batch` paints them in 3.6ms. Part of that gap is genuine scene difference — bench 4 parks at spawn while the full-frame runs were 12 frames of walking, so fewer wall pixels — but the subtraction was not a safe way to get the number and should not have been reported as one.

**2. The "~300ns/px, ~4× wide fills" figure follows from that bad subtraction and does not survive it.** 3.6ms over ~30,000 px is ~120ns/px against ~74ns/px for wide sequential fills. There IS a narrow-span penalty on this board, but it looks like **~1.6×, not ~4×** — small enough that no clever iteration order is going to pay for itself, which is exactly what the A/B then showed.

The A/B itself is unaffected by either correction: both modes saw identical spans, so 0.6× stands regardless of what the absolute cost is.

### What survives

`moy_gfx.fill_spans` is unambiguous and stays: **10.5ms → 0.03ms**, fixing a real defect where the T-Deck root canvas never had a native lane for `fill_rects` at all. That one was a bug; `col_batch` was a hypothesis, and it was wrong.

### nikola-j — 2026-08-05

## Shape B landed on dev (`c93d625`): native tri/sspr/tline + tline at every layer

The SPEC.md 6.1 set settled upstream (batch family deleted, `tline` specified — moy-spec `0836a2c`), and this lands the kernels: `moy_gfx.tri` (whole scanline walk in C — the span *arithmetic* was the 7.5ms, not the fill), `moy_gfx.sspr`, and `moy_gfx.tline` (16.16 fixed point, start/step reduced once so no per-pixel modulo survives). `tline` also lands host-side: `runtime/canvas.py`, DeviceCanvas fallback, both api tables, the web recorders (run-decomposed like sspr — no wire op), Lua automatic via the #67 trampoline.

`_FakeGfx` gained faithful ports of all three kernels, so the parity suite now exercises the native lane's marshalling on the host; bench + its Lua twin gained a tline row.

Per the ledger convention the numbers live in #58 (P4; S3 owed). Headline: all three verbs are frame-loop-priced now, and `provisional_tline` is pixel-identical on glass.

The `col_batch`/`rect_batch` questions this issue tracked are closed by the spec settlement: batching is the host's duty (the C gates already prove it), and the measurements that killed `col_batch` are recorded in SPEC.md 6.1 so they aren't re-derived.

### nikola-j — 2026-08-07

## Measured on glass, both boards (2026-08-07) — and the verbs are now libmoy's

The hardware-gated step is done, so that box is ticked.

**ESP32-P4:** all ten conformance scenes pass, eight core pixel-identical, `provisional`
and `provisional_tline` included (`tools/p4_conformance.py --serve` against moy-spec's
suite). Per-verb on the Bench cart: `sspr` 140.0 µs/op, `tline` 140.0, `tri` 117.5.

**T-Deck (S3):** `sspr` **320.0** µs/op, `tri` **300.0**, `tline` 280.0.

That S3 pair is the headline. #66's ledger still carried these as "the two interpreted
outliers on record" — `tri` 7.5 ms/op (Python span walk) and `sspr` 36 ms/op (per-pixel
correctness lane) — because that entry was written 2026-08-04 and `c93d625` landed on the
5th. So the native kernels are worth **25×** on `tri` and **112×** on `sspr` on the S3, and
nobody had recorded it. #66's body is corrected.

Since then the six 3D/geometry verbs stopped being transcriptions at all: `tri`, `sspr`,
`tline`, `circ`, `circb` and `line` are CALLS into vendored libmoy (`#97`, on dev as of
`f877cc8`). The reason was this issue's own kernels — `provisional_tline` failed on the
board by 2773 px (3.61%) while passing on the host, because the only lane exercising the
real C is on-glass conformance and it had never been run on that verb. Routing it through
the spec's raster took it to 0 differing pixels.

## Still open, and worth stating plainly

**The docs box is real.** `tri`, `trib`, `sspr`, `tline` and `rect_batch` are all wired
into `runtime/host_api.py` and reachable from carts today, and **none of them appears
anywhere in `docs/moy_cart_api.md`** — not in the drawing verb table, not in the text.
Five cart-facing primitives ship undocumented, which for a console whose audience learns by
copying the seed carts is the gap that matters most of what is left here.

I have not re-ticked the other boxes: the code for them is demonstrably in the tree, but I
verified the on-glass row and the docs row this session and would rather someone tick what
they have actually checked than have me guess from a grep.

### nikola-j — 2026-08-07

## Docs done (`77eebd2`, on dev) — and the split is the interesting part

All five verbs are now in `docs/moy_cart_api.md`: `tri`/`trib` in the drawing table,
`sspr`/`tline` in the sprites/tilemap table, `rect_batch`/`spans` in a section of their own.

**`tri` / `trib` / `sspr` / `tline` are documented as moy core's, not ours.** SPEC.md §6.1
and §7.1 define their pixels and we compile the spec's `libmoy` for them, so the entries are
deliberately terse and point at the spec rather than restating semantics that would then be
free to drift. They also carry the spec's own word — **provisional**: membership settled,
semantics may still move, §11's suite doesn't count them yet. Worth a cart author knowing.

**`rect_batch` / `spans` are documented as present-but-not-the-way-to-draw.** The spec
declined both after measuring, and the reasoning applies to us verbatim:

> Batching is the host's duty. A conforming host is expected to make repeated verb calls
> cheap; a cart is never asked to pre-pack its geometry.

Once the console gated its root canvas through C-side appends (#163), a plain `rect` call is
~26 µs on the S3 and the raycaster that motivated the batch ships without it. The first draft
of this doc had a worked example teaching carts to pre-pack a span buffer for software 3D —
i.e. documenting as best practice the precise thing the spec rejected — caught before it
landed. The entry now says reach for a plain `rect` loop first.

Remaining boxes are untouched: the code for them is in the tree, but I only personally
verified the on-glass row and this one, and a ticked box should mean someone checked.

### nikola-j — 2026-09-20

## The remaining boxes, checked — closing (2026-09-20)

The 2026-08-07 comments ticked the on-glass and docs rows and deliberately left the rest for someone who had actually looked. Looked now:

- **`tri` / `trib`, host + device** — `device/device_canvas.py:1652` / `:1675`, over vendored libmoy's raster since `f877cc8`.
- **`sspr`, host + device** — `device/device_canvas.py:1847`; native kernel `moy_gfx_sspr` at `native/moy_gfx/modmoy_gfx.c:680`.
- **`moy_gfx.tri` native scanline kernel** — `modmoy_gfx.c:643`. Built, and worth 25x on the S3 by the 2026-08-07 numbers (7.5ms/op interpreted to 300us).
- **Wired into the api tables, and reserved against kid shadowing** — `cart_api.py:600-602`, `cart_verbs.py:43`.
- **Golden-frame parity** — `tests/test_device_canvas_parity.py` exercises `tri`/`sspr`/`tline` through `_FakeGfx`'s faithful kernel ports, so the native lane's marshalling is covered on the host.
- **Demo cart** — the ray and tetra benches are Bench phases now (`061c243`), which is also where the Lua twin comparison lives.
- **`rect_batch` exposed to carts** — shipped, then **deliberately deleted on 2026-08-14** along with `spr_batch`/`spans` (`cart_api.py:277`). The Bench twins measured the two languages' draw paths indistinguishable at 300 calls/frame, so the batch verbs bought <=1ms at realistic call counts while costing every kid a second vocabulary that Lua could not call at all. The spec settled it upstream: batching is the host's duty. That box is answered **no**, not left undone.

Software 3D is reachable from a cart on both boards, the verbs are moy core's, and `docs/moy_cart_api.md` describes them. Nothing here is waiting on work.
