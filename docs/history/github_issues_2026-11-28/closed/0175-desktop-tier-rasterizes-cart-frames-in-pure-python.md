# #175 — Desktop tier rasterizes cart frames in pure Python: 86ms/f + 102KB/f vs the handheld tier's 9.7ms/f + 16.7KB/f

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:wm, area:webview, build:host
- **Author:** nikola-j
- **Created:** 2026-07-29
- **Updated:** 2026-08-01
- **Closed:** 2026-08-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/175

## Description

On the **windowed/desktop tier over a recording canvas** (the browser: both the wasm web runner and the device web view), a running cart costs **~86 ms/frame and ~102 KB/frame** — ~12 fps. The **same cart on the handheld tier is 9.7 ms/frame and 16.7 KB/frame**. Going fullscreen on the desktop tier does *not* help: it is the same cost.

This is not a bandwidth problem and not the composite. It is the **pure-Python rasterizer**.

## Measured (wasm runner under node, `--stage-only` dev dist, Brick Siege, 60–120 frames)

| tier | cmds/f | KB/f | ms/f |
|---|---|---|---|
| handheld 320×240 (one shared `CommandCanvas`) | 86 | 16.7 | **9.7** |
| desktop 1024×600, cart in a desk window | 1 | 100.2 | **86.2** |
| desktop 1024×600, cart fullscreen (play world) | 1 | 100.2 | **83.0** |

Splitting the desktop frame (instrumented `_blit_game` + `web_view._b64_indices`):

- `_blit_game` total: **1.22 ms/call**, of which base64 is **1.05 ms**
- therefore **~84.6 ms/frame (98.6%) is the cart rasterizing + logic**, not the composite

Desktop *chrome* is fine and should not be confused with this: an idle desk drew 2 frames in 60 at 2.19 ms avg (the redraw gate works), a tap costs 526 cmds / 18 KB.

## Why

With a distinct system canvas, `ws.canvas` is a real rasterizing `Canvas`, so every cart draw verb pushes pixels in pure Python; `wm_windowed._blit_game`'s `sbuf is None` branch then copies the whole 320×240 index buffer and ships it as one `["img", …, b64]` (76,800 bytes → ~102 KB base64 — matches the measurement exactly). On the handheld tier the game canvas *is* the `CommandCanvas`, so the cart's ~86 draw calls go straight onto the wire and nothing is rasterized. The browser-as-GPU design wins precisely when the wasm never touches a pixel — and the desktop tier currently opts out of it.

## Why this matters beyond the demo

- **The headless Zero (XIAO ESP32-S3) has no screen — the web view is its entire UI.** Remote *editing* and *playing* both run through this path.
- At the device's ~72 KB/s WiFi ceiling, 102 KB/frame is **~0.7 fps**. Unusable. 16.7 KB/frame is ~4 fps.
- It also blocks the public landing-page demo showing games on the desktop tier (#151).

## Ruled out

- **Compressing the image (RLE-then-base64) does not fix this.** It would address ~1.05 ms of the 86, and leave the 84.6 ms rasterize untouched. The instinct is wrong; the numbers say so.
- **Making the game canvas a `RecordingLayer` does not fix it either** (spiked): `RecordingLayer` is deliberately a *tee* — "BOTH a real rasterizing canvas … AND a recorder" — so it still rasterizes, and its deflayer model assumes a layer is pre-rendered once, not redrawn per frame. Measured 61 ms/f, still 103 KB/f, still shipping one `img`.

## The design that should work

Let the cart draw **into the `CommandCanvas` directly on this tier too** (zero rasterization, exactly what the handheld tier does), and give the recorder a **record-time viewport transform** — offset + integer scale applied to coordinates as they are recorded, so the game's commands land inside the window rect.

- **No protocol or JS-replayer change needed** for the placement: coordinates are baked at record time.
- **Clipping already exists** in the protocol — `clip` is in `RecordingLayer._VERBS` — so the WM can bracket the cart's stream with a clip rect and the cart cannot bleed onto the desk.
- `_blit_game`'s recording branch then becomes a no-op: the commands are already in the stream, positioned.
- Expected: the handheld numbers (~86 cmds, ~16.7 KB, ~9.7 ms) on the desktop tier — a **~9× CPU and ~6× bandwidth win**.

### Open questions for implementation

- `camera`/`clip`/`pal` state interaction between the cart's own use of those verbs and the WM's bracketing transform (does the transform compose, or does the cart's `camera` need to be folded in?).
- The game's pixels stop being readable on this tier (no `buf`). Audit readers — cover/thumbnail generation, screenshots (#126). The handheld web tier already has this property, so precedent exists.
- Carts that call `make_layer` (sakura, Hop Quest's terrain diet) — nested layers should be unaffected, but confirm.
- Whether the same transform lets the **device** web view stop shipping full-frame composites, which would compound with #76's per-surface delta.

## Repro

`firmware/web_runner/build.sh --stage-only`, then drive `web_boot.boot('/moy/carts', None, 1024, 600, True)` from `harness.mjs`-style node bootstrap and step frames with a cart open. The windowed tier itself landed alongside this investigation (`wm_windowed.py` un-denied from the web build; `web_boot.boot(windowed=…)`).

Related: #76 (device webview bandwidth / per-surface delta — different bottleneck, compounds), #73 (windowed WM), #151 (web runner), #66 (perf ledger).

## Comments (6)

### nikola-j — 2026-07-29

## Implementation reconnaissance — the design has one real collision

Looked at how the transform would actually be applied. Two useful facts and one problem:

**Good:** the protocol already has the two ops that would otherwise be the hard part. `["camera", x, y]` gives the game's window **offset** for free (one op, no per-command work), and `["clip", x, y, w, h]` gives the window **clip** for free. Both are already recorded verbs.

**Problem 1 — no choke point.** `CommandCanvas` has no single command-emit function: every verb appends its own literal (`self._cmds.append(["rect", int(x), int(y), int(w), int(h), c & 63])`, ~20 of them). So a record-time coordinate transform is either ~20 edits or a post-pass over the recorded slice with a per-verb coordinate map (which argument positions are x/y vs w/h vs radius vs colour).

**Problem 2 — `camera` collides with the cart.** `camera()` is a *cart-facing* verb. If the WM uses camera for the window offset, any cart that calls `camera()` itself clobbers the WM's placement. So offset-via-camera only works if the two **compose** — which means intercepting the cart's camera calls and adding the window origin, i.e. back to a wrapper rather than a free bracket.

**Problem 3 — scale has no op.** Integer upscaling the stream isn't expressible; `spr` takes a scale argument but primitives don't. Either add a `["view", ox, oy, scale]` op to the protocol + the JS replayer (ours, so tractable), or ship the game window at 1:1.

### Consequence for sequencing

A **1:1 first cut is available cheaply**: run the cart into the `CommandCanvas` with a clip bracket and a composing camera wrapper, no scale, no protocol change. That alone should deliver the handheld numbers (~9.7 ms/f, ~16.7 KB/f) for a 320×240 game window on the desk — a ~9× CPU win — and it unblocks the headless Zero, where any working framerate beats 0.7 fps.

Scaled presentation (the game filling a big window, or fullscreen on the play world) then wants a `view` op in the replayer as a second step.

So this is a focused piece of work with a clear staging, not a one-liner — the `_ViewportRecorder` wrapper that composes cart `camera` with the WM's origin is the real deliverable.

### nikola-j — 2026-07-29

## Per-verb breakdown — and why NOT to optimize `canvas.py` instead

Instrumented the game canvas's verbs on the desktop tier (Brick Siege, 30 frames). Shape, not absolutes — the wrapper itself inflated the frame 86 → 123 ms, and `_put` is nested inside `spr`/`map` so its time double-counts:

| verb | ms/frame | calls/frame | us/call |
|---|---|---|---|
| `spr` | 86.1 | 7.7 | 11235 |
| `map` | 84.7 | 1.0 | 84667 |
| `_put` | 34.0 | **17571** | 1.93 |
| `print` | 3.9 | 9.0 | 437 |
| `rect` | 1.5 | 182.5 | 8.2 |
| `cls` | 0.6 | 1.0 | 567 |

**~17.6k `_put` calls per frame** is the whole story. Every pixel goes through one function that applies camera offset, four clip comparisons, a `pal` remap and a `palt` test — deliberately, so all four pieces of draw state apply uniformly to every primitive.

The instructive part is `map`. Its Fold-2 region cache (#63) is working correctly — it is not re-rastering cells. But on a cache **hit** it composites the cached region with a `spr()`, and `spr()` here is a per-pixel `_put` loop, so the composite alone is the frame budget. On the device that same composite is **one native `blit565`**. The optimization is right for the target it was written for; it degrades to "the entire frame" only on a pure-Python canvas.

### So the fix is not "make the rasterizer faster"

`canvas.py` is not sloppy — `cls` is a bulk `buf[:] = ...` memset, `map` has a region cache. It uses fast paths wherever the semantics permit, and funnels per-pixel only where transparency/palt tests make a slice-copy incorrect. It is a **reference rasterizer**: its contract is to define exact semantics so the device's C kernel can be validated against it.

There *is* headroom in it (an opaque-row-run fast path in `spr`, slice-copying runs instead of per-pixel `_put` — the trick `cls` already uses). **We should not spend it.** The fix in this issue removes the rasterizing from the browser path entirely and lands at ~9.7 ms/f; optimizing a code path we are about to stop calling is waste. Recorded here only so the option is on the record and nobody re-derives it.

Root cause restated: three multipliers stack on exactly one target — per-pixel semantic funnel × **no `moy_gfx` in the wasm build** (deliberate: the web design is "the wasm never rasterizes a pixel", which is why only `moy_lua` and `moy_audio` are usermods there) × MicroPython-in-wasm being slower than CPython. The desktop tier accidentally put the reference rasterizer on the hot path of the one target with no native kernel.

### nikola-j — 2026-07-29

## Decision: the viewport fix, NOT `moy_gfx` in the wasm build

The two candidates are not alternatives to the same problem.

- **`moy_gfx` in wasm** fixes CPU (the 84.6 ms) and *only* in the browser-local wasm runner. It leaves the 102 KB/frame image intact — which is the only thing that matters for any device streaming over WiFi. At the ~72 KB/s ceiling, 102 KB/frame is **~0.7 fps whether or not the pixels were produced quickly.** It does nothing for the headless Zero or remote editing.
- **The viewport fix** removes both costs at once, on every target.

### It also inverts the architecture

The web design is "the browser is the GPU; the wasm never rasterizes a pixel" — which is exactly why only `moy_lua` and `moy_audio` are usermods there. Compiling a software rasterizer in so it can produce pixels the page then re-draws does the work twice: rasterize 76,800 pixels in C, base64 them, hand them to JS, have the page blit a full image — when the page could have replayed ~87 primitives. The viewport fix *restores* the intended design; `moy_gfx` would make the violation fast.

### The proof is already running (`node harness.mjs`, ALL OK)

The whole roster already runs **command-only** in the browser on the handheld tier — including both Lua carts:

| cart | cmds/f | KB/f | ms/f |
|---|---|---|---|
| shelf | 458 | 13.8 | 0.68 |
| brick_siege | 87 | 16.9 | **6.39** |
| sakura_lua | 124 | 27.2 | 7.98 |
| ray_lua | 167 | 4.9 | 4.66 |
| star_catcher | 21 | 0.8 | 1.06 |
| letter_blitz | 34 | 4.4 | 4.71 |

Brick Siege: **6.4 ms / 16.9 KB command-only vs 86 ms / 102 KB rasterized** — same cart, ~13×. So the viewport fix *extends a proven path*; `moy_gfx` in wasm builds new machinery to make an unproven one fast. Cost is asymmetric too: a new emscripten usermod (Makefile-fragment twin of the boards' cmake) plus index-buffer plumbing, versus a recorder wrapper.

It also compounds with #76: a command stream deltas (the per-surface delta is already built), a full-frame image cannot.

## Cleanest implementation — own the `camera` op, don't transform coordinates

Resolving the collision noted above: do **not** apply a per-coordinate transform (no per-verb table, no ~20 edits). One `camera` op already expresses translation for the whole stream and the replayer applies it. So:

1. On the recording desktop tier the cart draws into the **`CommandCanvas`** (no rasterizer at all — as the handheld tier does).
2. A thin wrapper **owns `camera`**: when the cart calls `camera(cx, cy)` it records the *composed* value (cart scroll + window origin); if the cart never calls it, the wrapper emits the origin camera once at the head of the game's slice.
3. Bracket the slice with **`clip(window rect)`** (already a recorded verb) so a cart cannot bleed onto the desk.
4. `_blit_game`'s recording branch becomes a **no-op** — the commands are already in the stream, positioned.

That is **O(1) per frame** and needs no protocol or replayer change. Only **scale > 1** needs something new (a `["view", ox, oy, scale]` op), so stage it:

- **Phase 1 — 1:1.** Game windows at native 320×240. Delivers the handheld numbers immediately and unblocks the Zero, where anything beats 0.7 fps.
- **Phase 2 — scaled.** The `view` op in the replayer, for big windows and the fullscreen play world.

### To verify during implementation

- The replayer's `camera` **sign convention** (composition direction) — unverified.
- `pix()` as a **read** cannot be served from a command stream. The handheld tier already has this constraint and the whole roster passes, so it is pre-existing and evidently not binding — but audit before assuming.

`moy_gfx` in wasm stays available as a later option *if* a cart ever wants genuine framebuffer read-back or per-pixel effects in the browser. Nothing needs it today, and the chrome does not (2.19 ms idle).

### nikola-j — 2026-07-29

## Revision (supersedes the camera-wrapper plan above): a WM-OWNED `view` op, cart `camera` untouched

Owner asked whether we could just rename the `camera` verb to dodge the collision. Two halves to the answer, and the second one is a better design than the wrapper I proposed.

### Do NOT rename the cart-facing verb

`camera(x, y)` is **normative in the public spec** — SPEC.md's verb table: "offset subsequent draws by `-x, -y`. No args resets" — and documented in `docs/moy_cart_api.md`. PICO-8 also has `camera()`, so the p8 port path depends on the name. Renaming it would churn the spec repo we just published to attract implementers, and break the p8 compat story, to solve an internal transport problem. No.

### DO stop *sharing* it — give the WM its own op

That is the right shape, and it beats intercepting/composing `camera` in Python:

1. **No interception, no composition math** → removes a whole bug class (I had flagged the replayer's sign convention as an unknown to verify; this deletes the question).
2. **Honest layering:** the cart's camera belongs to the cart; window placement belongs to the WM. Two concerns, two ops, composed by the replayer at draw time.
3. **It subsumes scale.** If the replayer is being touched anyway, carry `scale` in the same op — which collapses the earlier Phase 1 (1:1) / Phase 2 (scaled) split into ONE change. No reason to ship a camera hack first and then add `view` later.
4. **It fixes `clip` too — which the wrapper plan under-weighted.** `clip` is *also* a cart-facing, spec'd verb, so a WM `clip` bracket can be **overwritten** by a cart calling `clip()` itself, and the game bleeds onto the desk. An outer WM-owned viewport means the cart's clip **intersects** inside the window instead of replacing it. The wrapper plan would have shipped that hole.

So: `["view", ox, oy, scale, w, h]` — a WM-owned outer transform (origin + integer scale + bounds); the cart's `camera`/`clip` compose *inside* it and are never touched.

### The cost is small and single-sourced

- There is **ONE canonical replayer**: `runtime/web_view_page.py`, staged into both boards' `modules/` trees by the existing build pattern — so the change reaches the T-Deck and P4 pages automatically. (`firmware/web_runner/page_tail.js` is wasm boot glue, not command dispatch.)
- `camera` in there is **literally one line**: `else if(o=="camera"){caX=c[1]|0;caY=c[2]|0;}`. A `view` op is a second offset pair + scale + bounds, composed where `caX/caY` already are.
- **No spec change.** The draw-command protocol is internal transport, not the public cart API; SPEC.md is untouched.

### Useful data point: the collision is LATENT, not live

**None of the seed carts currently call `camera()`.** So the wrapper approach would have appeared to work today and broken the first time anyone used camera — and a p8 port would, since PICO-8 has it. That is a good reason to do this properly now rather than ship the composition hack and discover the hole later.

### nikola-j — 2026-07-29

## SHIPPED (working tree, uncommitted): the `view` op, measured

Brick Siege running in a desk window on the recording desktop tier:

| | cmds/f | KB/f | ms/f |
|---|---|---|---|
| before (rasterize + b64 image) | 1 | 100.2 | **86.19** |
| after (`view` bracket + commands) | 86 | **16.8** | **17.48** |

**~4.9× CPU, ~6× bandwidth.** The KB/f now matches the handheld tier's 16.7–16.9 exactly, which is the proof that commands are shipping rather than pixels. For a device at the ~72 KB/s WiFi ceiling that is ~0.7 fps → ~4.3 fps.

The residual gap to the handheld tier's 6.4 ms/f is the desktop's own chrome (1024×600 of desk around the window), not rasterizing.

### What landed

- **New WM-owned `["view", ox, oy, scale, w, h]` op** (`["view"]` = identity). Deliberately not the WM borrowing `camera`/`clip`: both are cart-facing spec verbs, so a cart calling either would clobber its own placement.
- **Replayer** (`runtime/web_view_page.py`, the one canonical source, staged to both boards): view state lives OUTSIDE cart draw state so `reset_state` cannot clear it; `camera` now composes on the view base (`caX=vBX+…`); `clip` shifts into target space and **intersects** the view bounds, so a clipping cart still cannot escape its window; `cls` fills the **view rect** rather than the whole canvas; `deflayer` saves/restores the view and runs identity inside (a layer renders in its own space). With no view active every register is its old value, so all other paths are arithmetically unchanged.
- **`DrawRecorder.view()` / `CommandCanvas.view()`** with a guard that **refuses scale != 1** rather than silently rendering unscaled.
- **`web_view.ViewCanvas`** — the command-only game canvas. It has no `buf`, and that is what the compositor keys on, so `_blit_game` needed **no change**: it already no-ops when the game canvas has no buffer.
- **`wm_windowed`**: window geometry hoisted above the cart's draw (it never depended on it) and the bracket emitted around it; `composite_game` bails early on a command-only canvas.
- **`web_boot`**: the windowed tier builds a `ViewCanvas`.

Full suite **1874 passed, 15 skipped**; `node harness.mjs` (the whole roster on the handheld tier) **ALL OK**.

### A bug worth recording, because the numbers lied

The first cut gated the bracket on `scale == 1`. In a default 2× window that meant **no bracket was emitted and no pixels were composited** — the cart drew unplaced at the desktop origin, unclipped. Every metric looked excellent (86 cmds/f, 16.7 KB/f, 21 ms/f) while the output was wrong. Only dumping the actual command stream (`view ops: []`) caught it. The bracket is now unconditional on the command path. **Lesson for the scale work: assert on the emitted ops, not just the frame cost.**

### Remaining

1. **Integer scale in the replayer** — `put`/`fr`/`im`/`imr` still map 1:1, so a windowed game sits 1:1 at the window's content origin instead of filling it. Purely visual now, not correctness, and the `view()` guard makes it impossible to ship a wrong frame in the meantime.
2. **The play world** (fullscreen on this tier) does not emit a bracket yet, so a fullscreen cart lands 1:1 at the origin rather than centered. Same fix, second call site.
3. Wire the device web view to the same path, which compounds with #76's per-surface delta.

### nikola-j — 2026-08-01

## Shipped and re-measured — closing

The `view` bracket landed as designed: the cart draws straight into the `CommandCanvas` on the desktop tier too, and `["view", ox, oy, scale, w, h]` places its span at record time (`web_view.py`, emitted by `wm_windowed._blit_game`). No rasterization, no full-frame `img`.

**Re-measured just now — same probe shape as the original (wasm runner under node, Brick Siege, 120 frames), both tiers in the same run:**

| tier | cmds/f | KB/f | ms/f |
|---|---|---|---|
| handheld 320×240 | 81 | 16.2 | 2.4 |
| desktop 1024×600, cart in a desk window | 90 | 17.3 | **2.7** |

Against this issue's numbers: **1 cmd → 90**, **100.2 KB → 17.3**, **86.2 ms → 2.7**.

The claim this issue makes is the *ratio between the tiers*, and that is now ~1.1× on both bytes and time where it was ~6× and ~8.9×. Read the absolute ms with care: the original was taken on a `--stage-only` dev dist and this is a production one, so the handheld baseline moved too (9.7 → 2.4). The desktop-vs-handheld comparison inside one run is the apples-to-apples part, and it is the part the issue is about.

The predicted knock-ons hold as well:

- **Bandwidth math in the body** — 102 KB/f at ~72 KB/s was ~0.7 fps. At 17.3 KB/f the same link is ~4 fps, i.e. the desktop tier now costs what the handheld tier costs. That is the number #153 should be arguing against.
- **The headless Zero** — remote play/edit over the web view now goes through the command path on both tiers.
- **#151's landing page** — the public site ships the desktop tier as the default tab, which was blocked on this.

Open questions from the body, as resolved: `camera`/`clip` compose (the bracket transforms at record time, the cart's own verbs ride inside it); layers are unaffected (sakura and the terrain-diet carts run); the game's pixels are indeed no longer readable on this tier, which is why the wallpaper/cover paths ship their own composites.
