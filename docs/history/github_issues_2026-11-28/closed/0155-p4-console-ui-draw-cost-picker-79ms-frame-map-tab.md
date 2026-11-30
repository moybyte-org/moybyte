# #155 — P4 console UI draw cost: picker ~79ms/frame, Map tab ~250ms, cover pop-in churns 15-20s on a first open

- **State:** CLOSED
- **Labels:** area:perf, area:editor, maturity:prototype, area:p4, area:launcher, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-25
- **Updated:** 2026-07-27
- **Closed:** 2026-07-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/155

## Description

Split out of the 2026-07-25 on-glass P4 session (owner report: "slow projects menu"). The tab-switch half was persistence (#154 + the shipped clean-tab guard); this is the remaining **draw** cost, which sets the ceiling on how responsive every console surface feels at 1024×600 / fs=2.

## Measured on glass (warm — covers cached, thumb sidecars present)

| surface | content draw |
|---|---|
| Editor: Config tab | 31ms |
| Editor: Code tab | 55ms |
| Editor: Music tab | 62ms |
| Editor: Blocks tab | 52ms |
| Editor: Scene tab | 95ms |
| Editor: Sprites tab | 133ms |
| **Editor: Map tab** | **249ms** (~4fps) |
| **Project picker (content layer)** | **79ms** (~12fps) |
| picker: card grid alone | 53–55ms for **7 visible cards** |

Every dirty frame re-renders the whole window content from scratch, so these ARE the interaction frame rates.

## Where the picker's 55ms goes

Instrumented canvas verbs for one grid draw (7 cards):

| verb | calls | ms |
|---|---|---|
| `rect` | **155** | **24** |
| `spr` | 4 | 7 |
| `print` | 11 | 6 |
| `rectb` | 18 | 4 |
| (Python-side logic between verbs) | — | ~22 |

**Covers are not the problem** — blitting all the cached cover images costs **2ms**, and a grid drawn with covers disabled costs the same 55ms. It's ~0.155ms per `rect` on mostly *tiny* rects, i.e. almost pure per-call dispatch — the #77 "the P4 is dispatch-bound" finding, now visible in chrome rather than in carts.

`chrome._blit_glyph` is the biggest single multiplier: it renders each 12×12 icon as **~17 `rect` run calls** (3 glyphs → 51 of the 155 rects here). Caching each `(kind, colour, scale)` glyph as a small indexed image and blitting it with one `spr` would collapse that to 1 call, on host and device alike, with no C change. The other ~104 rects want the same attribution treatment before optimising.

## Cover pop-in churn (first open at a new window size)

The **first** picker open at a given size runs ~15–20s at ~4fps: each cover that finishes bumps `ws._cover_gen` → dirties the shell → a **full ~250ms window repaint**, ×29 carts, while the budgeted decode builds the `thumbs/<w>x<h>.mct` sidecars. Self-healing and one-time per size (a warm re-open settles in ~2 frames, so the #86 sidecars do their job on the flash VFS), but it reads as broken the first time.
Candidate fixes: repaint only the card that landed (the #113 "repaint only the exposed band" idea at card granularity) instead of the whole shell per cover-finish; or a device-tier `prebuild_covers` gated on sidecars already existing.

## Levers, roughly ranked

1. Glyph sprite cache (one `spr` instead of ~17 `rect`s) — host + device, low risk, helps every chrome surface.
2. Per-card repaint on cover-finish — kills the first-open churn.
3. Attribute + reduce the remaining ~104 rects/grid-draw.
4. Map tab's 249ms — the worst single surface; unprofiled so far.

Re-measure any of this with `tools/p4_autotest.py` + the `py` serial probe.

## Comments (9)

### nikola-j — 2026-07-25

## Two levers landed (on-glass P4, 2026-07-25) + the resolution question answered

**"Is the P4 running at full resolution / is it upscaled 2×?"** (owner). The framebuffer is genuinely **native 1024×600** — `sys_canvas` is 1024×600 and its buffer is 1,228,800 bytes (= w·h·2, RGB565). No upscale. But the UI is drawn at **`font_scale = 2`**, so every glyph is the 8×8 petme128 font block-doubled to 16×16 (`layout.font_w == 16`), and icons/borders likewise — an effective *design* resolution of 512×300 in native pixels. That's why it reads as 2× upscaled. (The 320×240 game canvas scaled into its window is separate and by design.)

Dropping to `fs=1` would NOT help perf — see below, the cost is per-draw-call, and a crisper UI shows *more* content per screen, i.e. more calls.

## Finding 1: draw calls are ~100% overhead, and 94% of that was the Python wrapper

Timing fills of increasing size on glass:

| fill size | ms/call |
|---|---|
| 1×1 | 0.095 |
| 16×16 | 0.095 |
| 64×64 | 0.120 |
| 181×121 (21,901 px) | 0.205 |

So **~95µs fixed per call**, and pixels cost ~5ns each (200M px/s). At 60fps that is a budget of ~175 draw calls *per frame* — and one picker grid draw issues 155.

Layer split of a `cv.rect()`:

| layer | µs |
|---|---|
| raw `moy_gfx.fill_rect` (the actual work) | **6** |
| `_fill` wrapper | +50 |
| `rect` wrapper | +40 |
| **total** | **96** |

(Ruled out first: the CPU is at full 360MHz and a pure interpreter loop runs ~1µs/iteration — normal MicroPython. This is not a clock or heap-placement problem.)

**Shipped:** `device_canvas._fill`/`rect`/`rectb`/`print` hot paths — attributes hoisted into locals, `min`/`max` builtin calls replaced with comparisons, `_col` inlined, the batch break reduced to an array-header test, and the **#66 DRAW2 `ticks_us` pair gated behind a new `_prof` flag** (it was running on EVERY fill in a shipping build; 6µs/call — noise against a cart's big native verbs, which is why it shipped ungated, but ~6% of a chrome fill issued 155× a draw). `console.py`'s frame loop arms `_prof` with `batch_reset()` under perf capture and clears it otherwise.

Measured on glass with perf capture OFF (the real shipping path): **`rect` 103µs → 60µs**, picker grid 55ms → 45ms, picker content 79ms → 73ms. Both boards get it (the P4 stages this module). Remaining gap to the 36µs prototype is the `rect`→`_fill` method call itself; inlining it for the one hot verb is an easy follow-up.

## Finding 2: the #113 scroll-as-blit path NEVER armed on the desktop tier

This was the real "slow projects menu". Instrumenting a picker drag: **0 blit shifts, 33 full band repaints** — every drag frame repainted every visible card.

Root cause: `Launcher.set_layout()` called `self._region.invalidate()`, and `WindowedWM._install` swaps a window's layout context in to draw content and swaps the ROOT context back after — for BOTH grids. So `set_layout` runs several times per frame (**measured: 1040 calls in 4 idle seconds**), wiping the paint ring every time. `blit_shift`'s ring was always empty. (Note this is NOT cover churn — I checked: with the cover cache warm and `_cover_gen` completely stable, still 0 shifts. The cache is also nowhere near its bound: 6 entries / 66KB of 768KB.)

**Fixed:** dropped the eager invalidate; the ring's KEY is the real guard and now carries the grid rect (`lib_grid`) alongside canvas w/h, font scale, theme and item count, so a paint recorded under different geometry is unmatchable. `set_items` still invalidates (an item-list change alters pixels the key's length can't distinguish).

On glass, picker drag:

| | before | after |
|---|---|---|
| shift frames / band repaints | 0 / 33 | **33 / 0** (warm), 27 / 6 (scrolling into new cards) |
| drag frame time | ~73ms (13fps) | **26–37ms (~30fps)** |

Pinned by two host tests in `tests/test_scroll_blit.py` (`test_picker_blit_arms_in_a_window`, `test_set_layout_keeps_the_paint_ring`), both verified to fail on the old code.

⚠️ **Wants an eyeball:** this is the first time the picker composites via `scroll_rect` shifts inside a WINDOW buffer. The failure signature to watch is one-frame-stale shimmer on slow 1–3px drags, same as the Phase 7 checklist.

## Still open here

- The Map tab's 249ms content draw (worst single surface, unprofiled).
- The glyph sprite cache (`chrome._blit_glyph` still spends ~17 `rect` calls per 12×12 icon).
- The first-open cover pop-in churn (~15–20s at ~4fps, one-time per window size) — unchanged.
- Inlining `_fill` into `rect` for the last ~24µs.

### nikola-j — 2026-07-25

## Ghosting regression (fixed) + the picker-vs-Library comparison, measured

Owner on-glass report after the previous flash: *"the project picker is still slower than the play launcher picker, it also now duplicates images a bit while scrolling."*

### 1. The duplication was my regression — fixed and pixel-verified

`P4SystemCanvas.new_layer` is a copy of `DeviceCanvas.new_layer`'s body, and that copy **lost the `lay.RETAINED_FRAMES = 1` line**. So window buffers advertised the class default 2, which describes the ROOT DPI ping-pong; `blit_shift` therefore measured against the paint TWO frames back while the buffer actually held the LAST one, shifting by ~twice the real delta and leaving a ghosted second copy of every card. Latent until the ring fix above actually armed the path on the desktop tier.

Fixed. **Verified on glass**: after a 24-frame drag, the blit-shifted window buffer was compared byte-for-byte against a forced full repaint of the identical scroll state — **0 mismatches** across 1494 sampled pixels. `state` now also reports `win_retained` (`{'make': 1}`).

Pinned twice so the copy can't diverge again: a source grep over EVERY `new_layer` factory (`tests/test_micropython_spike.py::test_every_new_layer_pins_retained_frames_to_one`) and an on-glass assertion (`tests/test_p4_on_glass.py::test_window_buffers_are_single_retained_surfaces`).

### 2. "Picker slower than the Library" — it isn't, while dragging

Measured both on glass, 7 visible cards each:

| | Library (fullscreen 1024×600) | Picker (window 896×540) |
|---|---|---|
| full content draw | **181ms** | **67ms** |
| grid alone | 64ms | 42ms |
| steady drag frame | 34–37ms | **26–37ms** |
| drag shift / band frames | 34 / 8 | 33 / 0 |

The picker is *faster* on both the full draw and the steady drag. The Library's 181ms full draw is its live wallpaper cover-crop backdrop; the picker's 67ms splits as cls 14ms + dot grid 9ms (218 `cv.pix` calls at 43µs) + grid 42ms.

### 3. What the owner is actually feeling: the OPEN stutter

Opening PROJECTS costs **~5-6 slow frames of 240–350ms (~1.5s)** before it settles. The Library doesn't pay this because its covers are already warm from boot/the home shelf, while the picker's window uses a DIFFERENT card size (181×121 vs the Library's) and so needs its own cover set.

Good news: the #86 thumb sidecars are working — instrumented the open and got **3 sidecar hits, 0 misses, ~50ms each** (`thumbs/181x121.mct` etc. all present). This is no longer the 15–20s cold churn.

The remaining waste is structural and cheap to remove: **each landed cover bumps `_cover_gen` → dirties the shell → a FULL 67ms window repaint**, so six covers cost six full repaints (~400ms of pure redundant redraw) on top of ~300ms of reads. Two ways out, both already listed above:
- build all pending covers in ONE frame when they're sidecar-backed (~50ms each now, so 6×50ms + **one** repaint instead of six), or
- repaint only the card that landed instead of the whole window.

The first is a much smaller change now that sidecars make a build cheap, and it is the recommended next step for this issue.

### nikola-j — 2026-07-25

## Panel-by-panel sweep + four fixes (on-glass P4, 2026-07-26)

Owner goal: *"go panel by panel, do actions like tap and drag, log results, then optimize the worst offenders."* Built a repeatable harness for exactly that — **`tools/p4_bench.py`** (opens each surface, performs real taps/drags/scrolls/tab-switches, reports end-to-end frame ms + the per-Layer split).

**Methodology note that cost me an hour, worth recording:** timing a layer's `draw()` in isolation is *misleading*. A picker drag measured 26ms by content-draw and **181ms** by real frame — the difference being the window stamp and the desk backdrop underneath. Every number below is measured around `ws.frame()`, and only on frames that actually PAINTED (the redraw gate makes idle frames ~0ms no-ops, which drag any all-frame median to 0).

### Results (median ms per painted frame)

| scenario | before | after | fps after |
|---|---|---|---|
| settings scroll drag | 174 | **70** | 14 |
| files app drag | 136 | **58** | 17 |
| picker drag-scroll | 181 | **74** | 13 |
| window drag (settings) | 92 | 89 | 11 |
| *library drag (fullscreen reference)* | 40 | 41 | 24 |
| settings tap row | 243 | 233 | 4 |
| picker tap card (opens Editor) | 217 | 217 | 4 |

Windowed drags went from 3–4× the fullscreen reference to ~1.5×.

### The four fixes

**1. Settings rendered the whole wallpaper inside its own window (−61ms).** `SettingsLayer.draw` opened with `ws.wallpaper.draw(dt)` — the full cover-crop composite, into the window buffer, every frame — then covered it with the panel. Inside a WM window that is pure waste: the window already sits on the desktop wallpaper. **70ms of a 98ms Settings frame.** Fullscreen tiers keep the live wallpaper (the honest backdrop preview this app is partly about); windowed uses one flat fill. Also dropped a same-colour double fill (`cls(panel)` then a 272k-px panel rect in the same colour, ~9ms). Settings content: **98ms → 28ms**.

**2. The desk backdrop re-rendered under every window content scroll (−107ms).** `_BackdropLayer` served its retained cache only during a window drag/resize. Scrolling *inside* a window re-rendered the entire desk — wallpaper + icon column + bar — every frame: **107ms of a 181ms picker frame**. A content gesture now counts as a gesture, and once the cache has been laid into BOTH ping-pong buffers the restore is skipped outright (the window is stationary, so nothing outside it changes). 107ms → **0ms**. Kinetic flings are covered too (`_content_flinging`) — without that, release dropped straight back to the live desk and fling frames measured ~180ms against the drag's ~100ms.

**3. Every open window was re-stamped and re-chromed every frame (−~35ms per extra window).** An unfocused window isn't even re-rendered — just copied — yet each one cost a full ~24ms stamp + 9ms chrome. Measured: 1 window 56ms, 2 windows 99ms, **3 windows 144ms**. Now a settled window is skipped once its pixels are in both ping-pong buffers. The z-order rule that makes this sound: a repainting window overwrites the overlap of everything below it, so skipping is only legal for a contiguous run at the BOTTOM — `_lowest_dirty_window` returns that boundary. A window-shape signature (order/focus/geometry/minimised) voids every retained stamp, so no mutation site can be missed. After: 1→57ms, 2→**65ms**, 3→**75ms**.

**Verified pixel-exact on glass:** a full repaint and a skipping frame landed on the SAME physical ping-pong buffer, compared byte-for-byte — **0 mismatches across 175,543 sampled bytes**. (An earlier "41 mismatches" reading was my own flawed test comparing two *different* ping-pong buffers mid-settle.)

**4. Canvas hot path (−44µs per draw call).** Covered in the previous comment; shipped in the same tree.

Host pins: `test_settled_lower_windows_are_skipped`, `test_skipping_is_pixel_identical_to_a_full_repaint`, `test_moving_a_window_voids_the_skip` (tests/test_wm_windowed.py). 1689 pass; 11/11 on glass.

### The next lever, with its number

**Taps are now the worst case (217–233ms), and it's the same desk cost:** `launcher` = 106–128ms of those frames. A tap isn't a gesture, so the desk backdrop renders live. Fix 2 caches it only *during* gestures; the general form is a desk statics key (wallpaper id/gen, theme, icon set, bar text incl. the clock) + the same 2-frame streak, so ANY frame that doesn't change the desk skips it. That single change should take the tap cases from ~230ms to ~110ms, and it is the last big structural item before the windowed tier matches the fullscreen one.

Also still open from before: the Map tab's 249ms draw, the glyph sprite cache (~17 `rect` calls per 12×12 icon), and the picker's cover-open stutter (~5 frames × 240–350ms).

### nikola-j — 2026-07-26

## What it takes to reach 60fps — the bandwidth wall, measured

Owner: *"that still means we are below even 30 fps, how do we get to 60?"* Measured the ceiling directly rather than reasoning about it. 60fps = a **16.7ms** frame budget.

### The wall

| operation (1024x600) | ms | verdict |
|---|---|---|
| CPU `fill` of the whole screen — write-only, the cheapest possible full-surface op | **18.3** | **over budget** |
| CPU 1:1 full-screen copy | 26.9 | over |
| PPA 1:1 full-screen copy | 26.5 | over (re-confirms the existing "1:1 PPA is a wash" verdict) |
| full-screen `scroll_rect` | 31.7 | over |
| CPU fill at HALF res (512x300) | 4.7 | fits |
| **PPA 2x hardware upscale, 512x300 -> 1024x600** | **10.1** | fits |
| 80-row band `scroll_rect` | 4.0 | fits |

**The headline: you cannot touch the whole screen even ONCE per frame at 60fps.** A bare fill — no reads, no blending — is 18.3ms. Effective CPU write bandwidth is ~67MB/s and a 1:1 copy ~90MB/s (read+write), while the DPI scan-out is concurrently streaming 1024x600x2x60 = **73MB/s** out of the same PSRAM, permanently. That is the budget, and no amount of draw-call tuning moves it.

So 60fps is not a matter of shaving milliseconds off what we do — it requires **not touching most of the screen most of the time**.

### Three routes, in the order I'd take them

**A. Damage-based compositing — gets INTERACTIONS to 60.** An 80-row band scroll already costs 4.0ms. The reason a scroll costs 58-74ms today is that we still do a full-window stamp (24ms) and re-render the whole window content, even when only a band changed. Making the stamp damage-limited (`blit_strip_rect` over the union of the last 2 frames' damage — the same "stale by 2" rule the backdrop restore already uses) plus a band-only content repaint puts a scroll at roughly **band shift + strip repaint + small stamp ~= 8-14ms**. This is the direct continuation of tonight's three fixes and needs no new hardware tricks. **Scrolling and dragging at 60fps is reachable here.**

**B. Half-resolution UI + PPA upscale — gets FULL REPAINTS close to 60.** The UI already renders at `font_scale = 2`: every glyph is the 8x8 petme128 font block-doubled, every icon and border likewise. Its true design resolution is **512x300**. So rendering the UI at 512x300 with fs=1 and letting the PPA do the 2x upscale should be visually near-identical — while making every CPU pixel operation **4x cheaper** (full fill 18.3 -> 4.7ms) and costing one hardware upscale at **10.1ms, which is 2.7x faster than the CPU 1:1 copy it replaces** (the PPA only READS 153k px; the write is the hardware's). Async-submitted it overlaps the next frame's render. Caveat: 1px borders become 2px and any geometry not on the 2x grid shifts, so this needs an eyes-on pass before committing — it is a visual decision, not just a perf one.

**C. Triple buffering + async overlap — hides what remains.** Already on the #58 list (`present_pending` still blocks ~15ms on the DMA fence). Buys the render/DMA overlap rather than reducing work.

### Honest expectation

- **Scroll/drag at 60fps: yes, via A.** That is the interaction that actually feels choppy.
- **Full-panel repaints at 60fps: only with A+B+C**, and even then a cold panel open (which also decodes covers) will take more than one frame. That is fine — the goal should be *interactions at 60, transitions in a frame or two*, not every frame under 16.7ms.
- Anything that requires compositing the full screen per frame — a live animated wallpaper behind moving windows, say — is **out of reach on this panel at this resolution**, and should be designed around rather than optimised toward.

Recommended next step: **A**, because it is bounded, needs no visual sign-off, and is the same partial-repaint idiom already proven three times in this codebase tonight (desk backdrop skip, window stamp skip, scroll-as-blit).

### nikola-j — 2026-07-26

## Correction: the half-res idea is wrong — and the real lever is dispatch, not pixels

Owner: *"current font scale is just that, current — I'd like to SHRINK the font scale so kids get more real estate; the screen is a bit cramped. Is there no other way to draw it faster?"*

**Scrap route B from the previous comment.** Rendering at 512x300 and hardware-upscaling 2x would permanently lock in the chunky look — exactly the opposite of where this should go. Withdrawn.

And yes, there is a much better way. Re-measured, and the dominant cost is **not** pixel bandwidth:

| | us |
|---|---|
| one rect via the Python canvas wrapper | **52** |
| the same rect straight to the C kernel | **7** |
| **MicroPython overhead per draw call** | **45 (87% of the call)** |
| one `print` (8x8 text) | **115** |
| one native fill of 51k px | 251 (= 204M px/s — pixels are cheap) |

Fills push 204M px/s. It is the **per-call interpreter transition** that costs, and text is worse than rects. A 155-rect panel spends **8.1ms in dispatch and ~0.2ms in actual filling**.

### The fix already exists in this codebase — for sprites only

#43 solved exactly this for sprites: `spr_batch` / `moy_gfx.blit_batch` collapse N per-sprite MP->C calls into ONE, with the quads written into an int16 array. Confirmed present on the P4 today: `spr_batch=True`, `blit_batch=True`, **`fill_batch=False`**.

Rects and text never got the same treatment, and they are what console CHROME is made of.

- **`fill_batch`**: 155 rects, 8.1ms -> **~0.2ms** (155 array stores at ~1us + one kernel call at 7us).
- **`text_batch`**: at 115us a string, a panel with 25 strings spends 2.9ms in dispatch; batched it approaches the kernel cost.

### Why this matters specifically for SHRINKING the font scale

Halving the font scale roughly **quadruples the number of elements** on screen (more rows, more cards) while making each one 4x cheaper in pixels. So it trades bandwidth (which is fine — 204M px/s) for draw calls (the 52us wall). Shrinking the font today would make the UI *slower*, not faster.

With batch kernels in place that inverts: pixel work per element drops 4x, and the element count no longer costs 52us each. **Batch first, then shrink the font** — in that order a roomier UI is affordable, and 60fps stops being about hardware limits.

### Revised route to 60fps

1. **`fill_batch` + `text_batch` native kernels** (the #43 pattern applied to chrome). Biggest single lever; unlocks the smaller font scale. The auto-batch flush rule already exists — `flush_batch()` at the top of every non-spr primitive — so fills/text can ride the same discipline.
2. **Damage-based compositing** (route A, unchanged): stamp only changed rects instead of the whole window. Kills the remaining 24ms full-window copy on interaction frames.
3. **Triple buffering / async overlap** (#58) to hide what is left.

The earlier bandwidth numbers still stand and still bound *full-surface* work (a bare full-screen fill is 18.3ms, and the DPI scan-out permanently eats 73MB/s), which is why route 2 stays necessary — but the ceiling is much further away than that comment implied, because chrome should not be touching the full surface OR paying 52us a call.

I would rather land the C kernels fresh than half-write a native module overnight, so stopping here with the numbers rather than a partial build.

### nikola-j — 2026-07-26

## 2026-07-26 — full frame accounting, and the batching verdict

Built three on-glass profilers (`tools/p4_verbs.py`, `p4_blits.py`, `p4_frame.py`) that together account for a **whole painted frame**, because the first two attempts at "where does the time go" were both wrong. Two traps worth recording:

- Wrapping `ws.canvas` measures the chrome and **misses the panel** — a window's content draws against `win.buf`, which the layout context installs as `ws._sys_canvas`. That hid ~45ms of a 74ms frame.
- MicroPython won't hold an attribute on a closure, so the obvious `fn._wrapped = True` re-arm guard never sticks and every re-arm **nests another wrapper** — it double- and triple-counted whole scenarios.

### Where a windowed scroll frame actually went (before)

| phase | picker drag | settings scroll |
|---|---|---|
| content draw (into `win.buf`) | 39.0ms | 29.8ms |
| **window stamp** (`blit_strip` buf→screen, 1:1) | **29.5ms** | **23.9ms** |
| window chrome | 11.1ms | 11.5ms |
| desk backdrop layer | 8.1ms | 11.2ms |
| **frame (median)** | **75.7ms** | **69.9ms** |
| fullscreen Library [reference] | 40.3ms | |

Every big copy measures **60–73 MB/s** effective (2 bytes read + 2 written per pixel). That is the PSRAM wall, with the DSI scan-out permanently consuming ~73MB/s of it.

### The batching verdict: "batch the chrome" was the wrong shape

| op | µs |
|---|---|
| `cv.rect(x, y, w, h, c)` | 50.2 |
| `moy_gfx.fill_rect(...)` — the same pixels | 5.2 |
| an **empty** 5-arg Python method | 5.5 |
| `cv.print("Hello", ...)` | 71.1 |
| `moy_gfx.text(...)` | 31.9 |

The MP→C boundary is only 5.2µs; the Python frame is 45µs. So a deferred queue (the #63 `spr_gate` shape) would buy ~0.3ms/frame over drawing straight through, while costing a draw-ORDER contract across every other verb. **The win is deleting the Python frame, not amortising the boundary.**

Shipped instead: **native draw gates** — `rect`/`rectb`/`print`/`pix` become native callables that read live canvas state through a shared `DrawCtx` and draw immediately. Byte-identical to the Python path on the board (`tools/p4_gate_parity.py`: camera, clip, pal, float/negative coords, both font scales — 0 mismatched bytes).

Per call: rect **23.5×**, rectb 24.8×, pix 8.7×, print 3.9×. They also remove the #63 call-frame-spill **variance** — the Python rect measured 50µs on a fresh heap and 196µs on a warm fragmented one; the gate is a flat 8.3µs either way.

### Also shipped: chrome freeze

A window's strip/border/shadow is disjoint from its content stamp, so a quiet frame leaves them alone once both ping-pong buffers hold them (same rule as the desk cache and the window-stamp skip). The resize grip is exempt — it sits inside the content rect, so the stamp erases it every frame. Chrome: picker 8.2→1.9ms, settings 8.1→3.6ms.

### Result

| scenario | before | after | 
|---|---|---|
| picker drag-scroll | 75.7ms | **63.6ms** |
| settings scroll | 69.9ms | **56.3ms** |
| fullscreen library [ref] | 40.3ms | 38.8ms |

### What's left, and the honest ceiling

The remaining cost is **memory bandwidth, not draw calls**:

1. **The redundant 1:1 window stamp (24–29ms).** A scroll frame pays TWO full-window passes: `scroll_rect` inside `win.buf` *and* `blit_strip` buf→screen. Rendering the focused window straight to the screen (offset + clipped) would drop one of them. Biggest remaining lever, ~15-18ms, but it touches the retained-buffer contract.
2. **Content draw** (35ms picker / 26ms settings) — now mostly the in-buffer `scroll_rect` plus cover blits.

Worth being blunt about the target: at 1024×600, a full-surface scroll moves 1.2MB per pass, and at ~67MB/s that is ~18ms **minimum** for one pass. **60fps for full-region scrolling is not reachable on this hardware.** ~30fps is. 60fps is reachable for anything that does *not* move every pixel — taps, typing, partial repaints — which is where the remaining work should aim.

Note this also means a **smaller font scale is close to free**: the cost is per-pixel-moved and per-draw-call, and the gates made draw calls ~10× cheaper. More glyphs on screen no longer buys a proportional slowdown.

### nikola-j — 2026-07-26

## 2026-07-26 (later) — the write-allocate finding, and where the frame goes now

### Ledger

| surface | start of day | now |
|---|---|---|
| picker drag-scroll (windowed) | ~76ms | **20.0ms** (~50fps) |
| settings scroll (windowed) | ~70ms | **35.6ms** |
| library drag (fullscreen) | 40.3ms | 38.8ms |

Shipped, in order: native draw gates → chrome freeze → async stamp on content scrolls → **viewport + direct render** (no per-window copy) → DMA clear.

### The correction that mattered

I claimed a hardware floor of 18.8ms for a full-screen write and concluded 60fps was impossible. **Wrong.** That was the CPU's **write-allocate**: a write to PSRAM pulls the cache line in before writing it, so a "pure write" moves twice its bytes. 68MB/s of writes is ~133MB/s of traffic, which plus the DSI scan-out's 74MB/s sits on Espressif's documented ~200MB/s ceiling.

A DMA engine writes PSRAM without the CPU cache, so it does strictly **less** traffic:

| fill | CPU | PPA | |
|---|---|---|---|
| 894×503 (one window) | 13.2ms | 2.67ms | 4.9× |
| 1024×600 (full screen) | 18.0ms | 3.60ms | 5.0× |

Crossover ~150×90 (~13k px) — below that the rect is cache-resident and the CPU wins, so `PPA_FILL_MIN_PX = 16384`.

This also re-reads an earlier verdict: "PPA 1:1 copy ≈ CPU" was **not** evidence the bus was saturated. A copy moves the same bytes either way; only a fill discriminates, and nobody had run that.

### Two things re-tested and NOT changed

- **Scroll-as-blit (#113) is not a pessimisation.** `blit_shift` fires 35/43 frames and the partial band path is ~2× a full repaint. A repaint also re-runs every cover blit, which dwarfs the extra memory pass. (`tools/p4_scroll_ab.py`, with the controls it needs — warm every cover, reset the offset per run, interleave conditions.)
- **Moving WM logic to C buys ~nothing.** The whole Python orchestration is under 2ms of a 40ms frame; the interpreter tax was concentrated in per-draw-call dispatch, which the gates already took (50.2µs → 8.3µs per rect).

### Where the remaining time is

Bandwidth is no longer the binding constraint. Ranked next:

1. **Settings has no partial-repaint path** (#113 Phase 5) — now the slowest surface at 35.6ms against the picker's 20ms, purely because it repaints everything each scroll frame. This is a damage-tracking problem, not a bandwidth one.
2. **Large `rect()` calls don't reach the DMA fill** — they go through the native gate, which fills in C and never reaches Python `_fill`, so the gate needs the engine.
3. **Cover loading is slow on a first open** (owner-reported twice) — a decode cost, not a draw cost. Unmeasured so far.
4. `esp_async_memcpy` **refuses to install on P4** (returns False even for 1KB) — probably wants the AXI backend. Lower value now the big stamp is gone.

New tooling: `tools/p4_verbs.py`, `p4_blits.py`, `p4_frame.py`, `p4_scroll_ab.py`, `p4_gate_parity.py`, `p4_chrome_freeze.py`. Rule learned twice today: **re-measure every promising primitive at real size** — a 96KB microbenchmark said an SRAM bounce would be 3× faster; at 1.2MB it was slower than the direct copy, because the small buffers fit in L2.

### nikola-j — 2026-07-27

Heads-up for this issue's tables: the #159 L2-cache 128→256KB flag (2026-07-27) shifted every draw/bandwidth number here. The post-flag re-sweep (game roster, surface medians, clicks) is in #58's 2026-07-27 re-sweep comment — picker drag median is now 60ms, sprites 44, map/blocks 72, and the CPU-copy/fill arithmetic from the 07-26 comments is pre-L2. The dispatch-bound conclusion and the span-batch lever ranking are unchanged.

### nikola-j — 2026-07-27

Closing — this campaign's work all landed and its measurement role has been absorbed:

- **Shipped from this issue:** canvas hot-path diet, the native draw gates (rect 50 → 8.3µs, byte-identical via `p4_gate_parity`), chrome freeze, desk-backdrop cache on content scrolls, window-stamp skip for settled windows, viewport + direct render, the PPA DMA fill, the scroll-as-blit arming fix + the RETAINED_FRAMES ghost fix, and the cover pipeline work that took the picker open from ~1.5s of stutter to one frame (`1928a3d`/`daa58ef`).
- **Current numbers live in #58's ledger** (2026-07-27 post-L2 re-sweep: picker drag 60ms, sprites 44, map/blocks 72; open_picker 132ms / 1 frame). This issue's tables are pre-L2 history.
- **The remaining lever — the native span-batch verb + the scene renderer — is now #163**, spec'd from this issue's own attribution data. The Map tab's cost and the glyph-span feed are folded in there.
