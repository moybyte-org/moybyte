# #176 — Web runner frame cost scales with wasm heapsize: full-heap GC sweep at every JS→Python boundary (~0.13ms/MB/frame)

- **State:** CLOSED
- **Labels:** area:perf, maturity:prototype, area:webview, build:host
- **Author:** nikola-j
- **Created:** 2026-07-29
- **Updated:** 2026-08-01
- **Closed:** 2026-08-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/176

## Description

Owner report: "the wasm works worse than the webview". Measured, and the frame cost turns out to be dominated by something that is neither the console, the shell, nor the draw path: **the wasm GC sweeps the whole heap at every JS→Python call boundary, so per-frame cost scales linearly with `heapsize`.**

## The measurement

Same cart (Brick Siege), same tier (windowed desktop 1024×600), same build — only `loadMicroPython({heapsize})` varies:

| heap | ms/frame |
|---|---|
| 8 MB | 7.41 |
| 16 MB | 8.46 |
| 32 MB | 10.93 |
| 64 MB | 14.32 |
| 96 MB | 18.86 |

≈ a fixed ~6.5 ms plus **~0.13 ms per MB of heap, per frame**.

## How it was isolated

Driving the identical work *inside* Python cost **3.30 ms/f**, while calling it once per frame from JS cost **19.43 ms/f** (96 MB heap). Bisecting that 16 ms gap:

- **Not the payload.** Returning the 17 KB JSON string vs returning an `int` from the same work: 19.15 vs 19.96 ms/f — no difference. A micro-benchmark confirms marshalling a 17 KB string to JS is ~0.146 ms (≈0.000 ms/KB).
- **Not the shell, not JSON.** `driver.frame` (all shell drawing) is **1.83 ms/f**; `json.dumps` of the stream is **0.70 ms/f**.
- **Not the cart.** With perf capture on: cart `_update` 0 ms, `_draw` 1 ms, audio 0 ms.
- **It is the CALL.** Same work, 60 frames per single JS call instead of one: **3.19 ms/f** — a 6× drop. The tax is per boundary crossing.
- **A trivial call is cheap** (~0.022 ms), so it is not call overhead per se — it is the collection the boundary triggers, whose sweep scales with heap size, not with garbage (44.5 KB allocated per frame; `gc.collect()` on a freshly-collected 218 MB-free heap measures 0.00 ms, which is what initially misled me).

This is the documented behaviour of the variant, not a bug: `variant/mpconfigvariant.*` selects **`GC_SPLIT_HEAP_AUTO`** precisely so "collections defer to the JS↔Python call boundary (frame boundary for us)". The cost of that choice is a full-heap sweep every frame.

## Correction to earlier numbers in this thread

My probes ran with 64–96 MB heaps, so **every wasm ms/frame figure I posted above is inflated**. The shipped page uses **16 MB** (`page_tail.js`), which puts the desktop tier at **~8.5 ms/f**, not the ~17–19 ms I reported. The #175 command-vs-pixel *ratio* still holds (that baseline was rasterizing-bound), but the absolute after-figures were pessimistic. Probe with the page's heapsize, not a generous one.

At 16 MB the wasm (~8.5 ms/f) is actually **comparable to the host webview (9.27 ms/f measured on the same tier/cart)** — so steady-state average is not where the "feels worse" comes from. Remaining suspects, unmeasured: boot time (~560 ms plus fetching 946 KB wasm + 2.3 MB modules.json), worst-case hitches (48–163 ms full repaints), and the page's own per-frame index→RGBA blit at 1024×600 (614k pixels in JS).

## Levers, cheapest first

1. **Do not oversize the heap.** It is a per-frame tax, not a one-off. 8 MB measures 7.41 vs 16 MB's 8.46.
2. **Fewer boundary crossings.** 60 frames/call is 3.19 ms/f. A page must cross once per rAF, so this mostly argues against *extra* per-frame calls into Python (the audio-depth query, input application, etc. — fold them into the one frame call).
3. **Revisit `GC_SPLIT_HEAP_AUTO`.** It buys predictable collection points at the cost of a full sweep per frame. Building without it would concentrate cost into occasional larger pauses but lower the average — worth an A/B before assuming.
4. Reducing per-frame allocation is **not** a lever here: the sweep is heap-size-bound, not garbage-bound.

## Comments (3)

### nikola-j — 2026-07-30

## Root cause of the windowed tier's UI cost: the layer tee rasterizes for nobody

Owner question that cracked it: *"why is PLAY on the same wasm so smooth?"*

Because PLAY stopped rasterizing and the UI never did. The game canvas is a
`ViewCanvas` -- a pure recorder -- so a cart's ~86 draw calls become ~86 commands
and the wasm touches zero pixels. Window CONTENT goes through `RecordingLayer`,
which is deliberately a **tee**: "BOTH a real rasterizing canvas ... AND a
recorder". On a device the raster half IS the panel output. On a pure-web target
there is no panel, so every pixel it paints is discarded.

### Measured (windowed picker, drag gesture, 16MB heap, dev dist)

| | ms/frame |
|---|---|
| tee as shipped (rasterize + record) | **246.7** |
| record-only (raster half skipped) | **25.8** |

~90% of the frame was rasterizing for nobody. Shipped as an opt-in
`RecordingLayer.RECORD_ONLY`, set by `web_boot`: **246.7 -> 27.6 ms/f**, roughly
4fps -> 36fps on the gesture. Idle picker 2.12 ms/f.

Opt-in rather than default because only a consumer that never reads a layer's
PIXELS may set it. The web recording path qualifies -- `blit_window_from` /
`blit_strip` record a layer REFERENCE (`blit_layer_*`), they do not copy -- while
the device web view's Tee wraps a real DeviceCanvas whose panel still needs them.
`blit_strip_rect` (the one true pixel reader) exists only on the host `Canvas`.

Full suite 1878 passed / 15 skipped; roster harness ALL OK; worker protocol green.

### Also fixed on the way: scroll-as-blit leaked past its own gate

`CommandCanvas.RETAINED_FRAMES` was set to 0 (see the comment there: the browser
holds the last SHIPPED frame, and the #44 dirty gate ships nothing on a quiet
frame, so a shift can be emitted against a buffer that never received the paint it
is relative to -- owner-visible as scrolling going black on BOTH web transports).
That alone did nothing, because the gate LEAKED: `new_layer()` backs a
`RecordingLayer` with a real `SystemCanvas` and `__getattr__` forwards the missing
name to it, so layers still reported 1. On the windowed tier every window's
content is a layer -- exactly where the black was. `RETAINED_FRAMES = 0` is now
pinned on `RecordingLayer` too; a drag emits 0 `scr` ops.

A shift INSIDE a layer is the worst case: the layer's stream is cached by the
browser (deflayer) and replayed, so the shift re-applies on every replay.

### Still open

- **This is a mitigation for the black, not a root cause.** `test_scroll_blit`'s
  web case passed throughout, because it replays the FLAT stream with every frame
  delivered in order -- the one configuration the bug does not appear in. It
  exercises neither the #76 per-surface delta nor skipped frames. The assertion is
  inverted (not deleted) with that reasoning inline, so re-enabling shift-scrolling
  has to come back through it deliberately.
- **A drag still re-ships the whole window as a fresh `deflayer` every frame**
  (23 KB/f, one command carrying the entire picker). The next lever is the #54
  model: pre-render the scrollable grid into a TALL layer once and scroll by
  window-copy (`blit_layer` at a different offset), so a drag frame becomes one
  small command with no re-render. That is the P4's retained-cache philosophy
  translated for a stateless command stream -- the cache lives in the browser as a
  named layer instead of being an assumption about a framebuffer.
- Covers: they already ship by reference (`imgref cover:N`). The thumbnail hang was
  the assets payload re-base64ing EVERY cover on each request while the page's
  imgWant latch re-requested every frame one was missing. Coalesced + throttled to
  1/s as a band-aid; the real fix is an incremental assets response.

### nikola-j — 2026-08-01

**Status note, 2026-08-01** — this stayed open on purpose, and here is where it actually sits.

The GC policy landed (threshold + collect-on-idle in the worker) and the leak that made it urgent is fixed, so the pathological case this issue opened on is gone. What was *not* done is re-tuning the threshold now that the leak no longer inflates the live set — the number was picked against a heap that grew when it should not have. That remains the open work here.

One measurement from today that changes the arithmetic in the body: the desktop tier's frame cost is no longer dominated by the cart at all. Re-measuring #175's probe on a production dist, Brick Siege in a desk window is now **2.7 ms/frame** (was 86.2), and the handheld tier in the same run is 2.4.

That matters for this issue specifically, because the body's model is *fixed cost + ~0.13 ms/MB/frame*. When the fixed part was ~6.5 ms the heap term was a fraction of the frame; against a ~2.7 ms frame the same term is most of it. So the sweep-per-boundary cost is now **relatively larger**, not smaller, and a re-tune is worth more than it was when this was filed. Whoever picks it up should re-run the heapsize sweep against current `master` rather than trusting the table above — both ends of that ratio have moved.

### nikola-j — 2026-08-01

## Closing — owner call: the wasm works great now

Reopen if perf needs it. Recording what shipped and the one thread deliberately left, so a reopen starts with facts rather than archaeology.

**What fixed it**

- The heap **leak** that inflated the live set (the thing that made the per-boundary sweep hurt so much) is fixed.
- **GC policy in the worker**: threshold + collect-on-idle, so the sweep happens where a frame is not waiting on it.
- Indirectly but decisively, **#175**: the desktop tier stopped rasterizing cart frames in pure Python. Re-measured today on a production dist, Brick Siege in a desk window is **2.7 ms/frame** against the 86.2 this issue was filed alongside.

**What was NOT done**

The threshold was picked against a leaking heap and never re-tuned afterwards. If frame cost ever becomes interesting again, that is the first thing to look at, and the body's method still applies: sweep `loadMicroPython({heapsize})` across 8→96 MB on one cart and one tier, and fit the line. Do **not** trust the table in the body as a baseline — both terms have moved since (the fixed cost is far lower, so the ~0.13 ms/MB/frame term is now a *larger* share of a frame, not a smaller one).

That inversion is the reason to reopen rather than assume it is settled forever: the same per-MB cost is relatively more expensive against a fast frame than it was against a slow one. It just is not the thing standing between here and "works great" any more.
