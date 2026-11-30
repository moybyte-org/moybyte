# #220 — Guition JC8012P4A1C (10.1" ESP32-P4): ported and calibrated, ships as beta -- ESP-NOW needs the C6 reflashed

- **State:** CLOSED
- **Labels:** area:hardware, status:pending-decision, area:p4, maturity:device
- **Author:** nikola-j
- **Created:** 2026-09-06
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/220

## Description

**Status:** OPEN — ported and on glass (2026-09-06, hands-off overnight session); the open items below are decisions and a finger, not code.
**Relates to:** #58 (the Waveshare P4, whose port this is a variant of), #202 (the port kit this walked), #213 (hardware tiers — this glass is the "size/legibility testbed" `docs/board_ports_2026-08.md` predicted, not a tier).

## One line

The Guition JC8012P4A1C (10.1″ 800×1280 JD9365 MIPI-DSI, GSL3680 touch, ESP32-P4 + C6) runs the console — `firmware/guition_jc8012p4a1c/`, OTA id `guition_p4`, on-glass suite `tests/test_guition_p4_on_glass.py`. Its README is the authority.

## What landed

- **The P4 silicon became a shared tier**: `native/p4/` (`moy_dsi` parameterized by a `MOY_DSI_PANEL_*` board define, `moy_ppa`, `moy_ble_hid`, `moy_c6`) declared by a P4 board as a second `[native.p4]` source in `board.toml`; `device/dsi_panel.py` (the DSI compositor), `device/p4_canvas.py` (the PPA system canvas); `patches/p4_*.patch` behind two shared build-lib functions. The Waveshare's tree shrank to its backlight, touch and `run_desktop`; both boards were rebuilt and re-verified on glass.
- **A new shared touch driver**: `device/gsl3680.py` (RAM-loaded Silead part — the host uploads the panel's firmware after every reset; `modules/gsl_fw_jc8012.py` is the blob, `tools/gen_gsl_fw.py` transcribed it).
- Hardware-confirmed: JD9365 init 298 ms, 0 DSI underruns through a full boot + tour (PSRAM @200MHz holds the ~123MB/s scan-out), GSL3680 firmware upload 1.34 s + `0xB0 == 5A5A5A5A`, 36 carts seeded, PPA composite live, Lua runtime on, BLE scanning over the factory C6, OTA slot marked valid. App image 3.65 MB / 527 KB headroom in the 4 MB slot; ~7.9 MB VFS on the 16 MB chip.

## Open (owner)

1. **Touch calibration** — bring-up had no finger on the glass. `guition_p4_input.py` ships the factory demo's net mapping (`FLIP_Y=True`) as a guess; `moy_runtime.run_touch_calibrate()` or `py touch.flip_x = ...` over the dev channel, then bake the knobs.
2. **Orientation** — the console runs PORTRAIT (the panel's native scan). Landscape = a full-frame PPA rotate per chrome frame on a DSI that scans PSRAM continuously (the README has the arithmetic; the game composite alone would be free). The doc's "landscape-native glass is a hard requirement for a shipping desktop board" stands; whether this testbed wants the rotate built is the call. `MOY_DSI_MIRROR_XY` flips the image 180° at build time.
3. **The C6 runs Guition's factory slave** — BLE works; ESP-NOW has no shim (the link fails inert, by design); WiFi's hosted `Req_FeatureControl` RPC times out twice at boot (~10 s) against it. Flashing the Waveshare's `c6_slave/` image to this C6 is Phase D of `docs/history/espnow_p4_2026-08.md` on this board; the publisher stages no `c6` block for `guition_p4` yet.
4. **Site card** — CI builds the board (matrix row `guition_p4`, `OTA_IMAGES` entry) but the site's flasher has no card; `tests/test_site_flash.py` names the gap.
5. BLE keyboard unverified (nothing paired), audio (#82, same codec), the TF slot (LDO4), backlight PWM (one line when wanted).

## Learned (recorded in the port doc)

The stager prunes untracked `modules/*.py` at build — `git add` a new board's modules BEFORE its first build; one image shipped with no shell and booted to a bare REPL.

## Comments (15)

### nikola-j — 2026-09-06

**Landscape, decided and built (owner call, 2026-09-06 morning).** The desk is now 1280×800 on the portrait-scanning glass.

How: `device/dsi_panel.RotatedCompositor`. The console paints one persistent landscape buffer; `flush()` rotates it into the panel's scan buffers on the PPA (`moy_ppa.rotate`, new) — the whole frame when chrome painted; when the game composite was the frame's only write (the canvas's draw gates did not move — true of both the windowed player's quiet stack and fullscreen play, measured), ONE op scales+rotates the 320×240 game canvas straight into the scan buffer (`moy_ppa.rotate_scale`, new) and the top bar's strip rides along. Each of the two ping-pong scan buffers keeps a stale-rect list so a rect frame never lands in a buffer that is behind; `tests/test_p4_display.py` pins the bookkeeping (full-after-a-change once, then rects; a moved rect costs one 1:1 copy; `set_angle` re-fulls both).

Measured on glass:

| frame | cost |
|---|---|
| full rotate (any chrome paint, drags, scrolls) | ~48 ms — 4 MB of PSRAM traffic against the DSI's own ~123 MB/s read |
| quiet game frame (game canvas scaled+rotated in one op, plus the bar strip) | ~11 ms (Star Catcher fullscreen, 960×720 output; 358 rect frames vs 58 full over the tour, 0 copies/timeouts/underruns) |
| idle desk | nothing rotates |

So chrome moves at ~20 fps and a windowed game at its own tick. The lever left on the table is WM-side: describe chrome dirty rects to the compositor, and drags and scrolls would drop to rect cost.

Which way is up is `guition_p4_display.ROTATION` (90/270), live as `py comp.set_angle(...)`; the panel is driven unmirrored so that is the only knob. The first build's 90 came up flipped on the desk (owner), so 270 it is. Touch now swaps axes for the landscape desk (`SWAP_XY=True, FLIP_Y=True`), still uncalibrated: `run_touch_calibrate()` or `py touch.flip_x = ...` is the first thing to do with a finger.

### nikola-j — 2026-09-06

**Touch calibrated (2026-09-06, owner on the desk).** Three corner holds with the raw packets sampled over the dev channel: top-left (33, 17), top-right (1632, 27), bottom-right (1640, 875). The GSL3680 reports landscape, aligned with the desk as mounted (ROTATION 270) — no swap, no flips — in its firmware's own 1664×896 space rather than the glass's 1280×800 (the resolution sits in the firmware's config block). The shared driver now scales (`raw_w`/`raw_h`), the board's knobs are `RAW_W/RAW_H = 1664/896` with every flip off, and `tests/test_gsl3680.py` pins the decode against those packets. Item 1 closed; the C6 slave (items 3/4) and the site card are what remain.

### nikola-j — 2026-09-06

**A/B against the Waveshare 7″, same carts, fullscreen, same morning (2026-09-06)** — PERF medians over 8 s windows, `diag 1`, both boards on the desk (`fps` = drawn/looped; `draw`/`flush`/`chrome` in ms; the Guition's `flush` IS the rect rotate):

| cart (tick) | Guition 10.1″ (rotated) | Waveshare 7″ |
|---|---|---|
| Star Catcher (30) | 30/146 · busy 6.5 · draw 6 · flush 11 · chrome 2 | 30/207 · busy 4 · draw 11 · flush 0 · chrome 8 |
| Brick Siege (30) | 30/96 · busy 10 · draw 8 · flush 11 · chrome 2 | 30/172 · busy 5 · draw 14 · flush 0 · chrome 8 |
| Sakura Lua (30) | 30/70 · busy 13.5 · draw 12 · flush 11 · chrome 3 | 30/132 · busy 7 · draw 18 · flush 0 · chrome 9 |
| Sky Run (60) | **33.5**/61 · busy 15.5 · draw 9 · flush 11 · chrome 3 | **49.5**/49.5 · busy 19.5 · draw 15 · flush 0 · chrome 8 |

Reading: every 30-tick cart holds its tick with `miss=0` on both boards; the Guition's game frame costs ~6 ms more (the 11 ms scale+rotate replaces the Waveshare's ~5 ms PPA composite + ~8 ms chrome, which it skips), so its loop headroom is roughly half. The one 60-tick cart shows the bill: Sky Run 33.5 vs 49.5 fps. Chrome frames (full rotate, ~48 ms) sit at ~20 fps against the Waveshare's ~26 ms full-screen class. Panel side: same 60 Hz scan, 0 DSI underruns, twice the framebuffer.

`gfence_ms` on this board is the cumulative rect-rotate time (the compositor re-purposes the `ppa=`/fence slots — README); it is not a per-frame fence.

### nikola-j — 2026-09-06

**Free-running, measured.** The tick model never draws a cart faster than its manifest tick and STEADY/FREE only change how fast the divisor re-decides (in FREE, Sky Run on this board settles at divisor 2 = a steady 30 rather than STEADY's juddering 33.5; the 30-tick carts are unchanged at 30). So a DIAG word landed: `uncap 1` over serial — every loop frame draws, logic keeps its rate, never persisted — and `fps=` reads the draw+present path flat out. Same four carts, fullscreen, both boards, 8 s medians:

| cart | Guition 10.1″ (rotated) | Waveshare 7″ |
|---|---|---|
| Star Catcher | 46 fps (busy 21 ms: draw 6 + rotate 11) | 64 fps (busy 15: draw 11 + chrome 8) |
| Brick Siege | 42 | 57.5 |
| Sky Run | 38 | 50 |
| Sakura Lua | 38 | 64.5 |

The rotate is a flat ~11 ms on every drawn frame and that is the whole gap. Next levers, in order: the async rotate fenced at the next present (a 30-tick cart's pacing idle would hide all of it; Sky Run part of it), then WM dirty rects for chrome frames.

### nikola-j — 2026-09-06

**`"fps": "free"` landed (9b6d934; SPEC 5 in moy-spec 6c32e42).** A game whose logic is all `speed * dt` declares it and is not paced: one tick and one draw per loop frame, real dt clamped at 0.1 s. Undeclared carts keep 30, 60 stays 60, imports carry their stamp. Eight seed games declare it (audited: their bare `+= 1`s are event counters). Default mode on both boards after the flash, same bench:

| cart | Guition 10.1″ | Waveshare 7″ | before |
|---|---|---|---|
| Star Catcher (free) | **46 fps** | **62 fps** | 30 / 30 |
| Brick Siege (free) | **43** | **55** | 30 / 30 |
| Sky Run (60) | 34 | 50.5 | unchanged |
| Sakura Lua (30, Lua) | 30 | 30 | unchanged |

`uncap 1` stays as the diag for any cart; the free carts simply run that way. Next for this board is still the async rotate (a free cart would then draw at whatever is left after the rotate overlaps its own logic).

### nikola-j — 2026-09-06

## Performance levers left on this board (ranked, 2026-09-06)

The one number behind everything: the PPA moves ~85 MB/s between PSRAM buffers while the DSI reads ~123 MB/s from the same PSRAM, so a whole-frame rotate is ~48 ms and a game rect ~11 ms, and nothing makes a given copy faster (one PPA, PSRAM-bound; a CPU rotate is slower; DMA2D cannot rotate). Every lever below is "rotate less" or "rotate while doing something else".

### 1. Damage rects from the WM — the desktop lever
Every painted chrome frame is a 48 ms whole-frame rotate today, so drags and scrolls sit at ~20 fps. The windowed WM already knows the damage of exactly those frames: a drag computes its gesture union for the backdrop restore, a scroll/fling renders into the focused window's content rect, chips and the clock are the bar strip (already rotated separately). Hand those rects to the canvas (`note_damage`, the same trust the WM places in its own union for the restore) and the compositor rotates only them. A 700×500 window drag becomes ~0.7 MB instead of 4 MB: **~20 → ~40 fps drags**, scrolls similar. Anything the WM cannot describe (open/close, a theme change) stays one full frame. Order of work: first.

### 2. Async game rotate with a deferred present — the game lever
The 11 ms `rotate_scale` blocks the loop. Kicked non-blocking at flush and fenced at the next present, it overlaps the loop's input poll and the cart's own logic (the Waveshare's own composite-overlap design, `blit_async` + `present_pending`). A free cart then draws at whatever is left after the overlap: **Star Catcher ~46 → ~60-ish**, a 60-tick cart toward its tick. Needs the show deferred one loop (a few ms of latency at these loop rates). Second.

### 3. 45 Hz panel refresh — the bandwidth experiment
The DSI's 123 MB/s is a constant tax on every PPA op. `dpi_clock_freq_mhz` 60 → 45 cuts it by a quarter; the full rotate might go ~48 → ~40 ms and the game rect with it. One build to measure; LCDs can flicker below ~50 Hz, so it is try-and-look. Third, and only if 1 and 2 leave the desk wanting.

### 4. A 2× fullscreen viewport — a product choice, not a fix
A 640×480 composite writes 0.6 MB instead of 1.4 MB (~5 ms instead of ~11). Whether the game should be smaller on a 10.1″ screen is the owner's call; recorded so it is not re-derived.

### Not levers (so they are not re-proposed)
- A second paint buffer to overlap painting with rotating: the rotate is the long pole, overlap buys nothing until 1 shrinks it.
- Rotate-at-draw (rotated moy_gfx kernels): every text and sprite blit becomes column writes — the "kills blit perf" case `docs/board_ports_2026-08.md` priced before the port.
- Crisp pixels on the direct path: the PPA scaler is bilinear-only; crisp keeps the paint-buffer route (composite, then rect rotate) and pays ~5 ms more.

Measured baselines to beat are in the comments above (default mode: Star Catcher 46 fps, Brick Siege 43, Sky Run 34; full rotate ~48 ms, game rect ~11 ms; drags ~20 fps).

### nikola-j — 2026-09-07

## 2026-09-08 — levers 1 and 2 built and measured: damage frames and the async game frame

Both levers from the ranked list above are on this board (dev, one commit). Measured the same way on the same desk, `diag 1` unless marked shipping.

### Lever 2 — the async quiet game frame (`dsi_panel.RotatedCompositor`, `moy_ppa` nb ops + `wait(keep)`)

Shipping fps (diag OFF, `tools/p4_perf.py --board guition_p4`), against the 09-06 table above:

| cart | 09-06 | now |
|---|---|---|
| Star Catcher (free) | 46 | **62** |
| Brick Siege (free) | 43 | **60.5** |
| Sky Run (60) | 34 | **46** |
| Hop Quest | — | 46 |
| Letter Blitz | — | 40 |
| Sakura Lua (30) | 30 | 30 |

The game frame's `flush` went **12 → 2 ms** (the submit). The rotate itself did not get cheaper — the CPU stopped waiting for it: the quiet frame queues stale copies, the strip, a 1:1 PPA copy of the game canvas into a scratch, and the scale+rotate FROM the scratch, and the show waits for the next present, which fences with `moy_ppa.wait(1)` (everything but the scale+rotate, before the cart's tick can write its canvas). The rotate then overlaps the whole next frame. Over 500 Star Catcher frames the present found the rotate done 4 times and the following flush showed it 493 times: one loop of latency, and the PPA is now the bound (~15 ms of PPA work per frame: 3.6 copy + 11 rotate + strip), which is where 62 comes from.

Why Sky Run/Hop Quest stop at 46 and not 60: a 60-tick cart's loop frame costs ~22 ms at N=1 with diag on (draw 12–14 + ~8 ms of loop overhead, diag included), so the scheduler oscillates N=1/N=2; shipping (diag off) it reads 46. That is the loop's own cost now, not the rotate.

### Lever 1 — damage frames (`WindowedWM._hand_damage` → `note_damage` → rect rotates)

Desk gestures, `diag 1`, Settings window (512×480), drag = `drag 120 6`, scroll = three `swipe`s inside the window:

| | before | + damage rects | + async build (grow-over-copy, row-scoped PPA writeback) |
|---|---|---|---|
| drag: frame class | 105 full / 0 rect | 2 full / 119 rect | 2 full / 119 rect |
| drag: rotate cost per frame | 47.7 ms | 28.7 ms (113 stale copies) | **17.0 ms** (0 copies, 113 grown) |
| drag: fps | 12 | 15 | 15 (the WM's own paint is 31 ms of the frame) |
| scroll: rotate cost per frame | 47.7 ms | 16.2 ms | 16.2 ms |
| scroll: fps | 12 | 14 | 13 |

Three things learned building it:

- **The ping-pong copy was half the rect frame.** A drag's union lands in one scan buffer; the sibling then owes it, and copying it 1:1 from glass is as large as the union itself. Growing this frame's rect by the few px that cover the owed one (`_damage_rects` / the copy loop in `flush`) moves fewer bytes than the copy whenever the union moved little, which is every drag frame. And the sibling must owe only the frame's REAL damage, never the grown rect, or the trail compounds frame over frame — `tests/test_p4_display.py` pins both.
- **Each PPA op walked the whole 2 MB scan buffer's cache.** `rotate`/`rotate_scale` now scope the out picture and the C2M writeback to the rows the block lands on.
- **The WM's paint is the drag frame's other half**: 31 ms of `draw` on a drag frame is the WM (backdrop restore, window stamp, chrome) before the compositor sees it, so 17 ms of rotate lands the frame at ~48 ms (~20 fps with diag on). The next desk lever is on that side, not the rotate.

What describes a frame: the backdrop layer's union restore (or its "desk changed nowhere" skip), every window whose content rendered live or direct, every window whose chrome signature changed, the moving/resizing window. What declines to: a live desk paint, an overlay in the stack (toast/notice/menu/about/splash), a visible cursor, a description over 60% of the frame. `comp.damage_stats()` / `comp.async_stats()` over the dev channel read the meters.

Lever 3 (45 Hz DPI) not tried: the rotate no longer blocks anything, so its bandwidth would buy back only what the PPA-bound cap costs (62 → ~65).

### nikola-j — 2026-09-08

## 2026-09-08 — lever 1: the whole desk composites off the CPU

Built on top of the damage frames (commit above). Two changes: the paint buffer **ping-pongs** (two buffers, the PPA reads one while the console paints the other, the loop's present fences and shows the previous frame), and the **drag stamp rides the PPA queue** (`blit_strip_async` no longer refuses a rotated compositor -- it hands the moving window's content copy to the compositor, queued as the frame's first op ahead of the rect rotates that read it; the SRM engine completes in submit order, verified in the IDF driver's per-engine tail-inserted list).

On glass, Guition P4, `diag 1`, Settings window, drag = `drag`, steady-state from raw PERF (the summary tool averages the open/settle frames and under-reports; the honest number is the steady drawn fps):

| | before (damage frames only) | now |
|---|---|---|
| drag: rotate work / frame | 17.0 ms | **1.2 ms** |
| drag: CPU draw / frame | 31 ms | **~10 ms** |
| drag: steady drawn fps | ~20 | **34-35** |
| scroll: rotate work / frame | 16.2 ms | **1.4 ms** |
| scroll: drawn fps | 13 | **17.5** |

Games held (shipping, diag off): Star Catcher 62, Brick Siege 59.5, Sky Run 46 -- unchanged.

Three notes:

- **What moved the drag was the stamp, not a rotate trick.** A drag frame's dominant CPU cost was the 512x480 window content stamp through the write-allocate cache; deferring it to the PPA is where the ~2x came from. The rotate was already cheap after the damage lever.
- **The submit queue is 24 deep** (two frames of a drag's ops -- a stamp, up to six stale copies, three rects, the strip, and the frame before it may still fly). A full queue is a REFUSED submit, not a block: the IDF driver fails it outright, and the compositor fences and retries blocking, counted in `async_stats()[5]` -- an overrun is one slow frame, never a wrong one.
- **Left on the table:** the backdrop restore (`_blit_backdrop_cache`) is still a CPU `blit_strip_rect`, but it already subtracts the window body and copies only the thin exposed perimeter on a real finger drag, so it measured ~4 ms and was not worth moving. The synthetic `drag` command oscillates the whole title strip, which inflates it -- a real drag is lighter there than the harness.

`make test` green (4857 passed); the compositor, WM, content-freeze and shell-golden suites pass on the rotated path. One commit, cherry-pick candidate.

**Anomaly to verify on a clean tree:** this build's app image came out ~700 KB smaller than the 2026-09-08 parent build of the same board (2.95 vs 3.66 MB), entirely in the DROM/IROM segment, with identical frozen modules, seed roster and sdkconfig -- likely an incremental-rebuild artifact in the worktree's shared `.build`, not a code difference (every module and blob marker matches, all tests and the on-glass desk pass). Worth a from-clean rebuild before release.

### nikola-j — 2026-09-08

## The 60-tick gap on the Guition P4 is NOT loop overhead — the frame is PPA-serialized (2026-09-08)

Opened on the premise that ~8ms of every Sky Run frame is spent outside the
draw. With #210's stage meters given a rolling mean (`avg_us`, see #210), that
premise is measurably wrong, and the real shape is simpler and worse.

**Method.** `uncap 1` pins the draw divisor at 1 so the table is one frame
type, not a mix of `60/1` and `60/2`. `diag 1` (the meters are `perf_capture`-
gated), `ws.stage_meters.reset()` after the run settles, then `state`.
Sky Run, 535 frames.

### Stage table, Sky Run at tick=60/1, diag on (µs per loop frame)

| stage | before | after | note |
|---|---:|---:|---|
| inputs | 1351 | **1022** | GSL3680 poll + BLE keyboard poll + begin_frame |
| dev | 509 | 511 | serial dev channel, idle |
| idle | 79 | 85 | |
| pointer | 58 | 60 | |
| present | 1411 | **1810** | the PPA fence — *it grew by what inputs shed* |
| frame | 17064 | 17037 | handle_input + handle_pointer + ws.frame |
| backlight | 94 | 95 | |
| pump_tail | 116 | 110 | |
| tail | 120 | 120 | webhost + link, both inert |
| pace | 119 | 104 | |
| account | 245 | 242 | the PERF sampler, diag-only |
| **TOTAL** | **21166** | **21196** | 21.17ms → 21.20ms |
| **overhead** (non-frame) | **4102** | **4159** | |

Roughly half of the 831µs spread across the seven small stages is the meter's
own marks (~40µs per `mark`, diag-only), so the *shipping* overhead is ~3.4ms.

### The finding

The non-draw stages cost **4.10ms, not ~8ms**. The rest of what looked like
overhead is inside `ws.frame`: flush 2.14ms and chrome 2.83ms (CHROMEBRK:
bar 0.00, composite 0.75, cursor 0.07, stack-walk 1.06, router 0.95 — diffuse,
no single fat item; the bar is already cached).

**And cutting the head buys nothing.** Two real cuts took `inputs` from 1351
to 1022µs; `present` grew 1411 → 1810 and the loop period did not move. The
fence absorbs head savings 1:1, because a quiet game frame's composite is
**queued at the end of the CPU frame and fenced at the start of the next**,
with only the loop head in between:

```
period = CPU frame (17.0ms) + PPA chain (4.2ms), fully serialized
```

The chain is dominated by the previous frame's 320×240 → 1120×840 scale+rotate
(~1.9MB written), left flying by `wait(keep=1)` — but PPA completion is FIFO,
so the next frame's fence waits it out anyway. `async_stats` agrees: 298
deferred, 123 shown at the present, **175 shown late**.

### What that means for the target

A 60Hz cart on this glass needs its **CPU frame under 12.5ms**.

| cart | CPU frame | period | fps |
|---|---:|---:|---:|
| Sky Run | 17.0 | 21.2 | 46 |
| Hop Quest | 17.0 | 21.2 | 45 |
| Star Catcher | ~9.8 | 14.0 (+2 sleep) | 62 |

Sky Run's 17.0ms is cart render 9.25 + chrome 2.83 + flush 2.14 + ~2.8 other.
**No loop-side change reaches 60** — this is a render-diet problem (#66).

### Shipping fps (diag off, `tools/p4_perf.py --secs 12`)

| cart | before | after |
|---|---:|---:|
| Sky Run | 46.0 | 47.0 |
| Hop Quest | 45.0 | 46.0 |
| Star Catcher | 62.0 | 62.0 |
| Brick Siege | 59.5 | 60.0 |

At a **pinned divisor** the same carts read 46/45/62 before and after — so the
+1 is the divisor oscillation's noise, not a win. Recorded as a measured NULL.

### Shipped anyway, on their own merits (5133a25)

- `gsl3680.read` is **two-stage**: the finger count is byte 0 of the point
  register, so a frame nobody is touching reads one byte, not eight — 205µs
  against 375µs on the 400kHz bus. The cadence is untouched, so unlike a
  poll-rate change this cannot drop a tap; the point comes from the second
  transaction's own count, so a finger landing between the two reads is never
  paired with stale coordinates.
- `BleHidKeyboard.poll` early-outs when nothing is held, nothing arrived and
  the source is already clear. It was rebuilding an empty level state (three
  allocations + a `release_all`) every frame of every game with no keyboard in
  the room. The guard arms only after a pass applied an empty state, so the
  frame a key is released on always runs in full.

### Declined, with the reasons

- **INT-gating the touch read** (GSL3680 INT = GPIO21). It idles HIGH and
  never pulses with no finger down (228960 samples, 0 edges over 2s), and the
  pin costs 3.2µs against the read's 375µs. But whether it *asserts* on touch
  cannot be settled without a finger on the glass, and a wrong call stops touch
  entirely. The experiment that settles it: hold a finger and sample `Pin(21)`
  beside the finger count.
- **Re-ordering the composite's op chain** so the game→scratch copy is
  submitted first and `wait()` fences only it. Worth the 1.8ms fence and safe
  on aliasing (the copy is the only op writing the scratch), but it is the
  ping-pong staleness bookkeeping in the trickiest file in the tree and it
  lands at ~51fps, not 60. The double game canvas that would remove the fence
  outright was built, measured and reverted (`26e1f9f`).

### Next levers, ranked by the measurement

1. Sky Run / Hop Quest render diet — 9.25ms of a 12.5ms budget (#66).
2. Chrome 2.83ms: stack-walk 1.06 + router 0.95 are the two named halves.
3. The op-chain re-order above, ~1.8ms, if the frame ever gets near budget.

### nikola-j — 2026-09-08

## Lever 4a: the rotate's destination cache writeback is skipped where the CPU never writes

`b0c9d08` on a worktree branch (not pushed). Both A/B halves flashed from the
same worktree off dev's tip `f58d55b`, so nothing else moved between them.

**What changed.** `rotate`/`rotate_scale` take a `wb` flag (default: write
back). `RotatedCompositor` passes `wb=False` for the two destinations no CPU
write ever reaches, and keeps the writeback for the one that is CPU-painted:

| destination | wb | why |
|---|---|---|
| scan buffers (`_fbs`) | skip | CPU-filled once at init, and `moy_dsi.show()` msyncs the whole buffer at every present (including the init one). After that only the PPA writes them — `framebuffer()`/`back_buffer()` return a *paint* buffer on this path, never a scan buffer. |
| game-copy scratch | skip | written by the PPA alone; the rotate covers the whole buffer, and the driver's invalidate drops whatever a previous owner of that memory left dirty, so nothing can evict over the pixels. |
| paint buffer (drag stamp) | **keep** | the stamp lands beside this frame's CPU chrome — the 2026-07-10 desktop-trails bug. |

The driver's own sync is row-scoped (`ppa_srm.c` invalidates `pic_w * block_h`
from `block_offset_y`, not the buffer), so the skip only drops our own walk.

### Shipping fps (diag off, `--secs 12`)

| cart | before | after |
|---|---|---|
| Star Catcher | 62.0 | 62.0 |
| Sky Run | 46.0 | 46.0 |
| Hop Quest | 45.0 | 45.0 |
| Brick Siege | 58.5 | 59.0 |

### `--diag` (fps, draw/flush/logic/render/chrome ms)

| cart | before | after |
|---|---|---|
| Star Catcher | 61.0 — 7/2/1/4/3 | 60.5 — 7/2/1/4/3 |
| Sky Run | 37.0 — 10/2/0/7/3 | 36.5 — 10/2/0/7/3 |
| Hop Quest | 36.5 — 10/2/1/7/3 | 36.5 — 10/2/1/6/3 |
| Brick Siege | 55.0 — 9/2/1/5/3 | 55.5 — 9/2/1/5/3 |

### Per-flush cost, `overlap_stats()`'s own microsecond meters

The PERF `flush` column is integer ms and cannot show this. `rect_us / rect_n`
differenced over a 12s run can (diag off — these meters are unconditional):

| cart | before us/flush | after us/flush | delta |
|---|---|---|---|
| Star Catcher | 1933.9 | 1824.5 | −109 |
| Sky Run | 1904.9 | 1878.7 | −26 |
| Hop Quest | 1841.7 | 1841.7 | 0 |
| Brick Siege | 1897.9 | 1839.8 | −58 |

(after = mean of two runs; run-to-run spread was ~±15 us.)

### Verdict

**About 50 us off a ~1.9 ms flush (~2.6%), and fps does not move.** Report it as
what it is: the flush ms column is unchanged and no cart gained a frame. The
reason it is small is that the skipped walk was over CLEAN lines — the scan
buffers hold no dirty CPU lines by construction, and an `esp_cache_msync` C2M
over a clean range is already cheap (measured on the Waveshare: 122 us for a
clean 1.2MB buffer against 1510 us for a dirty one). The change is still worth
keeping — it is strictly less work per op and it is what makes the #58 half
correct — but it is not a lever that moves this board.

Clean afterwards: `moy_ppa.stats()` submitted == done, **0 timeouts**, **0
scan-out underruns**, 0 refused submits, over 46k rect flushes and 222 full
rotates.

`tests/test_p4_display.py` gained a guard that pins who passes the skip
(mutation-checked in both directions). Note for whoever owns
`tests/test_guition_p4_on_glass.py`: 8 of its 20 fail on dev's tip for reasons
unrelated to this — `ws.sys_canvas.RETAINED_FRAMES` reads 2 where it expects 1
(dev's tip sets `retained_frames = 2`), and the GSL3680 calibration reads
`raw_w/raw_h` 1640×865 where it expects 1664×896.

### nikola-j — 2026-09-09

## 2026-09-09 — the 10" desk: three owner-reported defects and the engine-bound scroll (dev `7d11c69` + the bounce commit after it)

**Reported:** a fullscreen game had no black borders and the background flickered; entering and leaving the Library was very slow.

### What was wrong, measured on glass

| symptom | root | fix |
|---|---|---|
| bezel flicker behind a fullscreen game | the PLAY world's letterbox is a `cls`, which is a PPA fill (or a direct `moy_gfx.fill`) — not a gated verb, so the frame read as *quiet*, only the game rect reached the scan buffers, and the two of them kept different Library pixels in the bezel | `P4SystemCanvas` counts its clears into the quiet snapshot (`cls` is now a paint-buffer write, three ints, no per-frame tuple) |
| PLAY tap → Library: **5.0 s** with PERF DIAG on, **0.44 s** off | `release_world` collected unconditionally (a collect on this board was 430–620 ms), and the MEMX diag's binary search for the largest block failed ~12 probes, each an implicit collect | collect + exit diags only when a run left a world; the probe is a doubling ladder that fails at most once |
| CHANGE → editor: **2.0 s**; the board slowed over a session | window buffers, the drag backdrop and evicted bar strips are heap_caps layers nothing collects, and nothing freed them: **−3.6 MB of PSRAM per Library→CHANGE→home round** (15.9 MB free at boot, 0.8 MB after four rounds), after which layers fell back onto the gc heap and every collect scanned their pixels — the collect grew from 80 ms fresh to 430–620 ms | layers come from the registry-backed `moy_alloc.alloc` (now cache-line aligned) and carry `release()`; the WM releases a window's buffer when it dies or is rebuilt, keeps the backdrop across a world flip, the bar releases an evicted or outgrown strip; the compact-first collect before a big layer moved to the gc-heap fallback, the only path it ever helped |

After: PLAY tap 10 ms + a 184 ms Library frame (first open 292 ms cold), CHANGE 235 ms first frame, PSRAM steady within 80 KB a round, both scan buffers black in the bezel, collect ~115 ms on a fresh desk.

### The scroll, and why "scroll-as-blit" was not the lever

The shelf/picker already shift-blit (#113, `draw_shift`, ~2 ms a frame). The per-verb breakdown of a picker-window scroll frame (1120×720, 44 ms) was **flush 28 ms** — the engine: the SRM reads PSRAM at ~40 MB/s (SRAM at ~4×, PSRAM writes ~140 MB/s), so the window rect cost 29 ms of engine time and the frame was engine-bound at 22 fps.

**`moy_ppa.rotate_bounce`** (the bounce commit): a worker task on the second core has the AXI GDMA copy the block's rows into one of two 40 KB SRAM bands while the engine rotates the previous band; transactions count as submitted at enqueue so the compositor's fences see them. Three traps, each one build: a CPU-side copy inside the call made the frame *slower* (18→29 ms — the engine's time used to overlap the next draw); a counting semaphore banked completions and ran the worker ahead until the engine queue filled; and a **7-row sliver last band never completed in the engine** and wedged every transaction behind it (deterministic `(1 fence, 23 flag, 9 submit)` timeouts until the last band overlapped the previous one). Blocks are full rows (a narrower block also lost transactions; the rows outside are current because the WM repaints into both paint buffers).

| frame | plain | bounced |
|---|---|---|
| picker window scroll 1120×720 | 44 ms (22 fps) | **21 ms (~40 fps)** |
| full-frame rotate | 47 ms | 25 ms (a scroll of full frames runs at 25 ms) |
| Settings window scroll 512×480 | 18 ms | 25 ms → stays plain (`BOUNCE_MIN_PX`) |

Byte-identical to `rotate()` for every angle; 30,000 bands, 0 timeouts; on-glass 20/20. `moy_ppa.bounce_stats()` carries the meters. A characteristic worth knowing: while a job runs, the CPU's own PSRAM copies crawl (the 80 KB bar strip blit is 0.3 ms idle, 6.5 ms under a job) — the bus is the ceiling now.

### nikola-j — 2026-09-16

## The teal blink on the 10.1" during fast games, 2026-09-16 (fix on dev `d904db4`, eyes still owed)

**Symptom (owner, on glass):** during Brick Siege, Star Catcher and Sky Run the whole panel blinks to a solid teal for a frame, every few seconds; not on Hop Quest or Sakura (30 fps); Brick Siege worst. Wallpaper is blue, no game paints teal, so the frame is foreign content.

**Not a regression of the 2026-09-15/16 cleanup:** reproduced on `6e9d64e` (the commit before it) and on `7ee94a5` (2026-09-08, the last revision this board was measured on, where the launcher also shows through under the game, which 7d11c69 fixed the next day).

**Ruled out on the board:** DSI bridge underrun (INT_ENA bit 0 set, INT_RAW never set across 751 reads during Brick Siege, hooked counter 0); DSI host errors (INT_ST0/1 clear-on-read stayed 0 over 487 reads); two shows inside one panel period (show-to-show gaps: none under 10 ms in 2253); the 2 MB cache walk in show() (67 us mean, 80 max); a teal-holding buffer at rest (both paint buffers black during play, the scratch and all three DSI framebuffers hold game content or zeros; a 26 Hz DMA-copied row sampler saw only game colours for a minute).

**What is wrong, by construction:** `esp_lcd_dpi_panel_draw_bitmap` only records `cur_fb_index`; the DW-GDMA transfer-done handler switches the link at the next end of frame. `RotatedCompositor` used two scan buffers; 97% of its frames are presented LATE (at the following flush), and right after that late show it rotated the new frame into `self._back` = the buffer the show had just left = the buffer the panel is still scanning until the next refresh. At 58 fps against a 51 Hz panel that is most frames.

**Fix:** `moy_dsi.refreshes()` counts the driver's refresh-done events (the on_refresh_done callback); the compositor uses all three scan buffers and never targets the buffer on glass (latest show followed by a refresh) or the one whose show awaits a refresh. Partner when free, third buffer otherwise. Both P4 suites pass, fps unchanged on the 10.1" (58 / 45 / 62), `_vsync_waits` 0, the third buffer in steady rotation because consecutive frames usually fall inside one refresh.

**Owed:** the owner's eyes. The teal frame could not be captured in memory (a mid-scan landing shows on glass, not in a buffer), so the fix is verified by construction and counters, not visually. The fixed image is flashed on both P4 boards.

### nikola-j — 2026-09-16

## Follow-up, 2026-09-17: `d904db4` did NOT remove the blink (owner, on glass)

With the three-buffer compositor flashed, Brick Siege still blinks teal on the 10.1". The mid-scan write it fixes was real (the counters show the third buffer in steady rotation because consecutive frames land inside one 51 Hz refresh) and the change costs nothing, so it stays; but it is not what the eye sees.

State of the hunt, so it is not re-run: not a DSI bridge underrun, not a DSI host error, not two shows in one refresh, not the `show()` cache walk, not a buffer holding teal at rest, not a mid-scan rotate. Rate-correlated (58-62 fps carts blink, 46 less, 30 never) and present on `6e9d64e` and `7ee94a5`. Next live toggles to try with eyes on the panel, none needing a rebuild: `crisp 1` (paint route instead of the direct `rotate_scale` from the game canvas), `py ws.comp._async = False` (blocking rotates), `py ws.comp.STALE_LIMIT = -1` (full rotates only), `py ws.comp.strip_h = 0` (no strip rotate). Whichever stops it names the path.

**Until it is found the 10.1" ships as BETA**: its flasher card and release notes should say so and name this blink.

### nikola-j — 2026-11-01

Status 2026-11-01 (owner, on glass): fast games no longer blink the panel, and WiFi works (README, about line 307). Left: the C6 still runs Guition's factory slave, so ESP-NOW has no shim until the C6 is reflashed.

### nikola-j — 2026-11-01

Settled (owner, 2026-11-01): the 10.1-inch Guition P4 stays beta permanently. The glass scans portrait and the console runs landscape, so every frame pays a rotation, and everything runs a little slower. It suits a single fullscreen app, such as a Home Assistant panel, better than general use. Fast games no longer blink, and WiFi works. ESP-NOW still needs the C6 reflashed, which is open item 3 in the board README.
