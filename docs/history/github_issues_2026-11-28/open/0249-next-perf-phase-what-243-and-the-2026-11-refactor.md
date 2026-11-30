# #249 — Next perf phase: what #243 and the 2026-11 refactor left

- **State:** OPEN
- **Labels:** area:perf, maturity:idea, build:device
- **Author:** nikola-j
- **Created:** 2026-11-02
- **Updated:** 2026-11-19
- **URL:** https://github.com/moybyte-org/moybyte/issues/249

## Description

Leftovers to take into the next periodic perf phase (owner cadence: features, then perf and refactor, then release; about 1.5 ms over dev is fine). Measured numbers go to the generated ledger (`docs/perf/ledger.md`, written by the board pass); #66 holds the story of each change.

**From #243 (UI consolidation, closed 2026-11-02):**
- [x] Notes on both P4s: every frame runs the app pass. Fixed in f160ab998 and e9bbf14b7; on glass an idle list, an open note and the list after a close paint nothing and run no pass, and 314 (`p4`) and 172 (`guition_p4`) frames the desk painted for its wallpaper ran no pass (comment of 2026-11-18).
- [ ] Home icons scrolling vertically, and the carousel.
- [x] The Guition S3 pickers' first frame. Fixed in 2f0fc06a8; on glass the open paints 44, 29 and 21 ms, against a 262 ms median and 443 ms max on 2026-10-22 (comment of 2026-11-18).
- [x] Guition S3 `test_a_stuck_run_with_the_vm_down_is_ended`: failed once in the 2026-10-30 board pass and wedged the next test; passed on rerun. The soft-reset suite tests are flaky the same way. Fixed in f0fb941d9 (a race in the on-glass waits; 20/20 from cold, comment of 2026-11-12).

**From the 2026-11 code-layout refactor (dev 3074c9afb → c0ef716de):**
- [x] T-Deck carousel fling and flicks: 29 → 30 ms. The cost is in the home's Python band frame (`home_hints` and friends are one lookup deeper); the C kernel bench is equal or faster. Fixed in ee9edf9a8 and c081b8758; on glass the fling's median is 27 ms and the flicks' 26 ms (comment of 2026-11-18).
- [ ] The Guition P4 popover-close states and the gc heap never giving an area back: #248.


**From the 2026-11-04 Brick Siege check:**
- [x] T-Deck Brick Siege at 52 fps: the FPS chip (now off by default; its cost is #250) and 0.8 ms of console Python, cut to 59 fps (885c20fdf).
- [x] Workstation attribute stores (67 µs each, ~300 µs a frame): moved to `ws.frame_state`, a plain holder (c99d26fad); Brick Siege on the T-Deck 58.3 → 59.0 fps.

**From the 2026-11-15 Guition S3 hunt:**
- [x] The S3's frames locked at exactly 20 ms once a frame's work passed about 17.5 ms. The wait was the fold's VM-side snapshot fence: it parked while the GDMA snapshot was in flight, and with both cores idle the copy landed on the next 10 ms tick. The fence polls now (d0ec0b4de). Star Catcher on the Guition S3 went from 50.0 to 58.8 fps, or 60.0 fresh; the numbers are in #66's comment of 2026-11-18.



**From the 2026-11-14 P4 platform review (hypotheses, none measured on our boards; detail in the comment of that day):**
- [x] LP RAM served as "internal" memory: check whether the Lua heap, the wasm tier, the ELF loader or `moy_kmem` ever receive a pointer in the LP RAM range when internal RAM runs short. It can: IDF v5.5.6 registers the LP SRAM (RTCRAM, `CONFIG_ESP_SYSTEM_ALLOW_RTC_FAST_MEM_AS_HEAP=y` on both P4s) and the 8 KB SPM with `INTERNAL | 8BIT` at low priority (`components/heap/port/esp32p4/memory_layout.c`). None had yet: on both P4s the LP heap's low-water equals its free size, 29,576 of 30,312 B. Internal SRAM is now one set of caps, `MOY_KMEM_SRAM_CAPS` (moy_kmem.h). On a P4 it adds `MALLOC_CAP_DMA`, which every L2 SRAM heap has and the LP SRAM and the SPM lack. `moy_kmem`, the Lua heap, the wasm run stack and the meters take it, and `tests/test_native_platform.py` guards it (9b2a56f33).
- [x] 128-byte L2 cache line: measured on the Waveshare P4, keep 64 (owner, 2026-11-18). At 128 the drag, Brick Siege, Star Catcher and the idle desk are slower, only Jet Teapot gains over 1 ms, and ESP-Hosted 2.12.12 fails every SDIO send (the numbers are in this issue's comments). The PPA, rotate alignment and PSRAM allocations follow the configured line since e150dc2f5; `device/p4_canvas.py`'s snapshot offset still assumes 64.
- [ ] Shell rows drawn into an internal-RAM strip and moved to the framebuffer by the DMA, in place of CPU writes into the scanned PSRAM buffer: try it on one surface.
- [x] The longest single cache sync in a window-sized block copy, and whether it shows in audio starves. Measured 2026-11-18: the longest is the full-framebuffer present (306 µs), not a block copy (≤25 µs); no audio lost.
- [x] Flash writes during play: whether a save stalls the frame loop and the audio on both cores. Measured 2026-11-18: a card save stalls the frame (T-Deck ~207 ms, P4 ~66 ms, once a minute while pmem is dirty) and never the audio; an internal-flash write drops P4 audio. When the flush runs is an owner call.



**From the 2026-11-15 read of another ESP32-P4 kernel's published notes (ideas, none measured on our boards):**
- [x] A build guard for 64-bit math in hot code (3b63270a7): scan the hot objects (the raster, the frame loop, the audio feeder, the kernel's per-frame paths) for calls to the compiler's 64-bit helpers (`__udivdi3`, `__divdi3`, `__umoddi3`, `__moddi3`, `__muldi3`) on both the S3 and the P4 builds, and fail on a new one. A 64-bit multiply the compiler inlines makes no call, so it shows only in the disassembly.
- [ ] PIE SIMD for a U-mode ELF module on the P4s: `native/moy_elf/moy_umode.h` lazy-enables the FPU for a module and never PIE or a hardware loop, which IDF aborts on from a task. Worth doing only when a native cart needs it.



**From the 2026-11-16 P4 window-drag split (numbers in #58's comment of that day; the drag is CPU-bound, about half of it Python). Runs after the architecture guards (#260):**
- [x] Shadow coverage computed once per gesture and blended into the backdrop restore in one pass (`draw_unders`, `moy_shape_shadow`): projected 3–5 ms.
- [x] Waveshare P4: present the PPA-stamped frame when the stamp completes, not at the next flush; `claim_back` spins 3.3 ms on 68 of 70 frames.
- [x] `wm._route_key` calls the focused app's `handle_input` every frame with no input: 1.5–2 ms on both P4s.
- [x] The WM's own Python in `_draw_windows`, including about 0.4 ms of runtime qstr interning.
- [x] Re-measure with `moy_prof.phase` (branch `dragsplit`, 293ebad25, lands with the first of these). If Python is still about a third of the frame: the window layer as one C call per frame over a list Python rebuilds only on change (the #43 pattern), not the WM in C.
- [x] A 100 ms collect about every 7 s of dragging on both P4s. A drag frame allocates about 12 KB and leaves about 3.4 KB of garbage, spread over many sites: `_draw_windows` 7.5 KB (the app window 2.2 KB, `_lowest_dirty_window` 0.7 KB, `_shape_sig`), the desk layer 4.0 KB, and the upcalls 1.7 KB. Fixed in df94a6182; on glass a 20 s drag collects nothing on either P4, and the heap grows about 230 B a frame (comment of 2026-11-18).
- [x] ~~The window layer as one C call per frame~~: measured 2026-11-17 and not built. On `p4` the drag sits at 1.5 refreshes of the 69.7 Hz panel (22.1 ms) until a frame's work falls below about 15.6 ms (today 19.6 ms). The best real batch saves 1.9 ms of work and no fps, and even a layer with no Python at all reaches only 47 fps. `guition_p4` is bound by the PPA rotate (about 17 ms per drag frame) and stays at about 30 ms whatever the CPU saves.
- [ ] `p4`: frame work must fall about 4 ms, to ≤15.6 ms, to leave the 45 fps step. 2026-11-18: 19.3 → 17.7 ms, 46 → 49 fps (two `moy_shape.c` commits); the shadow pass is PSRAM-bound at about 6.2 ms, and the rest is scattered (chrome 2.0 ms, window Python about 3 ms, `ws.frame` glue 1.75 ms). The one-buffer beam-race probe tears and saves 0.35 ms of work: not pursued.
- [x] ~~`guition_p4`: fewer or smaller rotate rects per drag frame, fewer copies of the rects a buffer missed, and rotating a window's body straight from its canvas (`moy_present_rot.c`)~~: dropped (owner, 2026-11-18): no optimization work for the Guition P4's rotated desk.
- [x] Mark further apps `KEYS_IDLE` (only Settings is marked), each checked against `UiHost.keys`' `owed` contract.

## Comments (22)

### nikola-j — 2026-11-02

Guition S3 Brick Siege Lua re-measured (2026-11-02, diag off, uncap off, wifi off, 3 runs each): pre-refactor 3074c9afb reads 52.7 / 52.6 / 52.6 fps, and c0ef716de reads 52.3 / 51.7 / 51.9. That's about 0.2 ms a frame, within noise. The A/B's 58.6 baseline was a single run. Not a regression.

### nikola-j — 2026-11-03

**Queued after OS phase 1 (owner, 2026-11-03):** Brick Siege on the T-Deck read LOOP 20.9 ms (~48 fps, diag on) on dev bdc1136fe during the P1.1 spike, against #66's 52.5–55. First confirm under #66's procedure (fresh boot, diag off, frames drawn); if real, profile it (`tools/prof_sample.py`, `moy_prof`) rather than bisect.

### nikola-j — 2026-11-04

**The drop is real, and the diag overlay does not explain it.** Brick Siege on the T-Deck: `board.py tdeck perf "Brick Siege" --secs 16`, WiFi off, uncap off, median of 2 s drawn-frame windows.

| build | chip off (fps) | chip on, as shipped (fps) | diag on + chip (fps) |
|---|---|---|---|
| dc01101c (2026-10-22) | 59.8 / 59.7 / 59.5 | 59.2 / 59.2 | 54.0 |
| dev 432f7bf59 | 56.3 / 57.0 / 57.2 | 52.0 / 52.3 / 53.4 | 46.5 / 47.0 / 47.0 |

At dc01101c the cart sat at the ~60 fps ceiling (`--uncap` doesn't lift it), so the regression is at least this large.

**Where the time goes**, in µs per frame, timed by wrapping methods on the live console:
- **The FPS chip costs 1609–1676 µs**, against about 300 at dc01101c. The bulk is two `ui_draw.perf` calls at about 490 each. Inside a game frame every moy_ui call runs with the caches cold: the measure call takes 325 µs in the frame and 46 µs when repeated at once.
- **About 0.8 ms of Python is new with the chip off.**
  - `handle_input`: 1440 vs 1057. `_menu_keys` (~114) and `_bar_keys` (~62) are new.
  - `procs.frame`: 135, new with the task manager.
  - `_overlay_sig` runs twice a frame at ~100 each.
- The sampling profiler (`prof_sample`) shows a flat profile, the same with the chip on and off.
- Logic, render and the draw verbs cost the same in both builds.

**Lead:** the same function ran about 0.3 ms faster from RAM than as frozen bytecode in flash, over 3–4 same-boot A/Bs. That is suggestive, not settled.

**Ledger caveat:** `board.py perf` and `p4_perf.py` send `diag 0`, which also turns the FPS chip off. So #66's rows are chip-off, not the shipping configuration.

Commit 7b190ad58 (branch p249) makes the chip one paint call, patching only over a compiled cart. It saves 0.1–0.2 ms, which is within noise. The T-Deck, Guition S3 and Guition P4 board passes had 0 failures, and preflight was green. The Waveshare P4 pass is still to run.

### nikola-j — 2026-11-04

**Fixed on dev** (9e1881f71, cebc8f86c, cd7755c2a, 885c20fdf).

- **SHOW FPS is off by default** (owner, 2026-11-04). The chip's own cost (1.6 ms a frame on the T-Deck) is #250.
- **Per-frame console Python cut**, chip off. Brick Siege on the T-Deck:
  - Fresh boot: **59.5 / 58.7 / 59.3 fps** on the new image. The old image measured 57.8 / 57.0 / 56.5 / 58.4 and 57.2 / 56.8 / 57.1 / 58.4 / 58.4.
  - Same-boot A/B (old vs new Python swapped in RAM, 4 rounds): old 58.08 / 57.39 / 59.11 / 57.75 (mean 58.08), new 59.13 / 59.38 / 59.53 / 59.25 (mean 59.32).
  - Console part of the frame: 2816 → 2518 µs.
    - `_overlay_sig` 209 → 93.
    - `handle_input` 1088 → 908; `_menu_keys` and `_bar_keys` are no longer called per frame.
    - `procs.frame` 116 → 87.
    - `BackStack.top()` 226 → 86 (the native binding keeps the interned name).
    - Workstation stores skipped when unchanged: about 225 µs.
- **RAM vs flash bytecode: no effect.** Five modules in RAM gave +0.2 fps against a spread of ±0.9, for 86 KB of heap.

**Next lever:** a Workstation attribute store costs 67 µs (MRO walk over 9 bases), and five unskippable per-frame stores cost about 300 µs. They are moving onto a plain holder (owner, 2026-11-04).

### nikola-j — 2026-11-04

Store item done (c99d26fad): 58.3 → 59.0 fps for Brick Siege on the T-Deck; the numbers are on #66.

### nikola-j — 2026-11-12

The flaky-test item: both Guition S3 tests passed 20/20 from a cold boot. The code allowed a race in the on-glass waits (two lines in one serial read), fixed in f0fb941d9 (refactor phase 0, #258). The full Guition S3 suite passed 100/0. The two Doom VM-down tests that ran before the 2026-10-30 failure were skipped (Doom isn't on that board), so the final gate's pass covers that order.

### nikola-j — 2026-11-14

**P4 platform review, 2026-11-14: five speed hypotheses.** None is measured on our boards. Each has a test; numbers go to #66 / #58 when they exist. Code references are `origin/dev`.

**1. LP RAM handed out as internal memory.** Cheapest to check.
- On the P4, LP RAM is uncached and slow per word. IDF can serve a `MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT` request from it once the main internal heap is short.
- We ask for exactly those caps on hot paths: the Lua heap (`native/moycore/moycore_lua.c:170`), the wasm tier (`native/moy_wasm/modmoy_wasm.c:160`), the ELF loader (`native/moy_elf/modmoy_elf.c:74`) and the kernel allocator (`native/moy_kernel/moy_kmem.c:32`).
- Nothing in `native/`, `docs/` or the rules names LP RAM.
- The symptom would be a slowdown that depends on how full internal RAM is, so it would not reproduce on a fresh boot.
- **Test:** log any of those pointers that fall in the LP RAM address range on a P4 under memory pressure. **Fix if it happens:** refuse that range.

**2. 128-byte L2 cache line.** Largest possible gain, real risk.
- Both P4 boards run the 64-byte default. `sdkconfig.board` records why: the ESP-Hosted option we enable to save internal RAM breaks SDIO transmit DMA alignment at a 128-byte line (upstream EHM-250).
- So the trade is that RAM saving against whatever the longer line gives PSRAM copies, the framebuffer paths and SD reads.
- **Test:** one P4 board, A/B on glass with the Wi-Fi link soaked, plus an audit of anything aligned to 64.

**3. Shell rows through an internal-RAM strip.** Largest structural change.
- `native/p4/moy_ppa/modmoy_ppa.c` already states the mechanism: a CPU write to PSRAM reads the line in first (write-allocate), so it moves twice its bytes. That is why fills of 16,384 px and more go to the DMA.
- Text, small fills and widget rows still go from the CPU into the buffer the display is scanning; #58 names that full-screen write as the wall.
- The banded SRAM path behind CRISP PIXELS is the precedent.
- The strip has to be large enough to keep DMA jobs few: per-job submit cost is what made queued sprite batching a dead end.
- **Test:** route one surface's rows through a strip (Settings scroll) and compare painted-frame time.

**4. Cache syncs with interrupts masked.** Affects hitches, not average fps.
- A cache sync runs with interrupts masked, so a large one delays audio and input.
- Our PPA and block-copy paths write back and invalidate whole row ranges before each submit. The size of the largest single sync is not known.
- **Test:** time the longest sync in a window-sized `fbcpy` and compare against audio starve counts. **Fix if it shows:** sync in pieces.

**5. Flash writes during play.**
- A flash write stalls both cores' caches. #154 tracks the save's duration, not whether it stalls the frame loop and the audio.
- **Test:** a save during a running cart with the audio starve counter and the frame meter on.

**Likely under a millisecond, listed so they are not rediscovered:**
- `esp_random` is slow per word; it matters only in a loop (`moy_seal.c`).
- A critical section and a sequentially consistent atomic load are both costly on this silicon; relevant only on a per-verb path.
- A task's first float use pins it to that core, which can defeat a core split.

### nikola-j — 2026-11-14

## Candidate drag lever: one buffer, written behind the beam

Nothing here is measured on our boards. It is a read of another ESP32-S3 desktop's compositor and its published numbers, against the drag rows in #66.

**What their drag frame is.** ESP32-S3 N16R8, VGA 640×480 at 8 bits per pixel, one 300 KB framebuffer in PSRAM. Dragging a 488×357 window repaints 184,000 pixels a step, from scratch, in C: no retained content. Their reported split is 3.2 ms render, 0.9 ms copy to the framebuffer and 10.4 ms waiting for the beam (68 FPS by their count).

| | the S3 desktop | Waveshare P4 (#66) |
|---|---|---|
| drag frame | about 4 ms of work | 15-24 ms alone on the desk, 23-35 ms over other windows |
| pixels | 640×480, 1 byte | 1024×600, 2 bytes |
| framebuffers | one, tear-free by beam racing | three, flipped |
| bound by | CPU render in internal RAM | PSRAM bandwidth against the DSI scan-out |

**The mechanisms, in their compositor:**
- Damage is at most 12 rectangles, merged when the union wastes under 256 pixels.
- Each dirty strip is painted into a 20 KB scratch buffer in internal RAM, then copied to PSRAM once. Nothing draws into PSRAM directly.
- The copy waits until the scan-out has passed those rows, from a moving ns-per-pixel estimate of its own cost. One buffer, no tear, and the damage is written once.
- The scan-out ISR and the GUI share a core. On separate cores their beam race stopped working (the cycle counters are not in step) and scan-out slack fell from 186 to 55 µs.
- The pointer is overlaid in the scan-out bounce buffer and never touches the framebuffer.

**What could transfer to the P4s.** The lever #66 names for the menu, close and glide rows is that each change is painted once per buffer. A single front buffer written behind the beam removes that repeat, and the release frames that repaint every buffer with it. Two things it rests on, neither checked:
- a beam position from the DSI controller good enough to time a write against (vsync plus a cycle count is the obvious source);
- our drag frame restores the backdrop by READING PSRAM as well as writing it, so the write-side saving may not be the frame's bound.

**What does not transfer.** The T-Deck and the Guition S3 drive panels with their own display memory, so there is no scan-out to race. The 8-bit framebuffer and the from-scratch repaint are their format and their toolkit, not a lever for ours.

**One of their numbers needs reproducing before anything is planned on it.** 184 KB copied to PSRAM in 0.9 ms is about 200 MB/s, against their own 35 MB/s PSRAM write figure. Their explanation is that the writes land in cache lines the scan-out has just loaded; 184 KB is larger than the S3's data cache.

**A first probe.** On the P4, present a scripted drag (`drag 200`) from one buffer with the stamp timed off vsync, and read whether it tears and what `wmr/wmw/wms` cost against the three-buffer path.

### nikola-j — 2026-11-15

Two items from the 2026-11-15 Guition S3 hunt.

**1. The radio comes on only when a kid asks for a match.** Today a cart that declares `multiplayer` turns the radio on at `Player.start` (`runtime/run/player.py:837`) and announces its title, so two consoles running the same game pair with no lobby. The price is paid by every solo run:
- power saving is off for the whole run (battery on a handheld);
- radio contention with the board's other traffic;
- on an S3, until 6a54fda44, about 42 KB of internal SRAM held until reboot, because the WiFi driver was stopped and never torn down.

Proposal (owner, 2026-11-15: "multiplayer on only if you go host/join"):
- A multiplayer cart starts solo with the radio off.
- The pause menu, and the card a cart is launched from, gets **Play with a friend**, which turns the radio on and announces the cart. The existing handshake pairs the two consoles and re-runs the cart as a match.
- When the match ends, the radio and the driver come down.
- It is console-level, not a menu in the cart: the cart API never tells a cart how player two arrives (`docs/netplay_v1.md` §6), so Brick Siege, Harpoon Pop and their Lua versions need no change.
- What is lost is the automatic pairing of two consoles that simply launch the same game.

**2. The S3's frames lock at exactly 20 ms.** On the Guition S3, any Python frame whose work passes about 17.5 ms takes exactly 20 ms (50.0 fps). That happens with PERF DIAG or `perf_hud` on, and after a multiplayer run before the SRAM fix. About 7–8 ms of the frame is the VM blocked inside the loop's frame stage, outside draw, the flush drain and the fold snapshot wait (under 1 ms), and it ends on the 10 ms FreeRTOS tick (FREERTOS_HZ=100).

Ruled out:
- loop pacing (`b_sleep` is not reached for a free-running cart);
- the panel feeder and flush (blocked 0);
- the fold snapshot (DMA, no fallbacks);
- the gc heap;
- the native emitter;
- the task table.

Next: per-phase timestamps inside the frame stage (draw end, the fold arm/latch, `moy_axs_decide_window`, the flush kick) to find the stage that ends on the tick. Open candidates: a wait in the composite/present upcall, a lock shared with the input task (whose I2C touch read is paced by `vTaskDelay`), or the VM giving up the GIL around a tick-paced wait.

### nikola-j — 2026-11-15

**Item 1 refined (owner, 2026-11-15): the cart has its own menu; the lobby is the OS's.**
- **Cart side:** one new verb in the public verb table (moy-spec; Python and Lua agree verbatim), e.g. `invite()`, called from the cart's own menu (Brick Siege's title gets a "2 players" item).
- **OS side:** `invite()` opens a system lobby: Host, Join (the nearby consoles running this cart), Cancel. Where the board has a second keyboard, it is offered as well (today's local 2P). The radio is up only while the lobby or a match is open. A formed match re-runs the cart with `players() == 2`, as now. Cancel returns to the cart, solo.
- **The cart still never learns the transport** (`docs/netplay_v1.md` §6): it asked for a player, not for the network.
- **Carts with no menu:** the pause card offers the same lobby.
- **Cost:** the spec verb, a lobby surface (touch, pad and keyboard paths, goldens), and a menu item in Brick Siege, Harpoon Pop and their Lua versions.

### nikola-j — 2026-11-15

**Item 1 decided (owner, 2026-11-15), replacing the two earlier versions above: the cart asks for players, and the OS owns the lobby.** This is the shape of the Switch's controller applet.
- **Cart side:** one verb in the public verb table (moy-spec; Python and Lua agree verbatim). The cart calls it from its own menu, e.g. Brick Siege's title gains a "2 players" item. The verb names how many players the cart wants and returns when the OS answers: the players' count, or cancelled.
- **OS side:** the verb opens a system lobby. It offers Host and Join (nearby consoles in the same cart), plus a second keyboard where the board has one (today's local 2P), and Cancel. It has a touch path, a gamepad path and a keyboard path.
  - The radio is up only while the lobby or a match is open, and the driver comes down when the match ends (6a54fda44 frees the S3's internal SRAM).
  - A formed match re-runs the cart with `players() == 2`, as now (lockstep needs a common start).
- **The cart still never learns the transport** (`docs/netplay_v1.md` §6): it asked for players, not for a network.
- **Solo play never touches the radio**, so the automatic pairing of two consoles running the same cart goes away.
- **Work:**
  - the verb in moy-spec;
  - the lobby surface, with its goldens;
  - the radio's bring-up moving from `Player.start` to the lobby;
  - a menu item in Brick Siege, Harpoon Pop and their Lua versions.

**Declined (owner, 2026-11-15): StreetPass-style background exchange.** Few would use it, and it would hold RAM and the radio while no game runs.

### nikola-j — 2026-11-17

**2026-11-17, the flags from the KEYS_IDLE pass, and the drag levers measured:**

**The flags.** None was caused by abd22500f.
- **Jet Teapot frame ms** follows the teapot's turn, about 9 s, so a median of 2 samples landed on either half of it. Fixed: the pass's frame is now its samples' work over their drawn frames, and a compiled cart takes 5 samples.
- **The desk idle collections on guition_s3** were the suite's leftover garbage tipping over inside the 6 s window. Fixed: the pass collects before the window. A runtime A/B with the home's KEYS_IDLE on and off showed the idle desk allocates nothing.
- **guition_p4 drag 33 → 30 fps:** noise. The A/B read 33.0 on both sides.

**`p4` drag, the curve conflicts with the step.** Replacing `draw_unders` (7.1 ms) with a CPU spin gives fps that rises with every ms cut:

| spin | drawn fps |
|---|---|
| 7 ms | 48.2 |
| 6 ms | 50.6 |
| 5 ms | 56.3 |
| 3 ms | 60.9 |

The earlier batch probe saw no change from 19.6 to 17.7 ms of work. A spin also removes `draw_unders`' PSRAM traffic, so it may overstate the gain. The direct test is a real cut. The cheapest one is per-column weights for the side bands' middle rows, which removes `mask_at` per pixel, about 1 ms.

A PPA shadow blend was rejected: the PPA rounds differently from the CPU, so the host's and the device's pixels would differ, and there is no PPA blend client.

**`guition_p4` is bound by PPA traffic,** with a floor of about 27 ms. Each drag frame has one rotated rect (about 554×516) and about 0 missed copies, so trimming rects pays about 1%. The lever: the body is stamped into the paint buffer (about 430 KB), then rotated back out of it. Rotating it straight from the window's canvas would remove about 40% of the PPA's bytes. That needs the `moy_flush`/`moy_present` race review first.

### nikola-j — 2026-11-17

**2026-11-17: the step model holds on `p4`.**

A real, byte-identical cut gave the shadow's side bands per-column weights, cutting `draw_unders` from 7.39 to 6.94 ms. Over 5 rounds each, the drawn fps was 45.5 mean both before and after, and LOOP stayed at 21.4 ms. The `frame=` stage fell by 0.45 ms and `present=` rose by the same amount.

The spin curve was the removed PSRAM traffic, not the saved CPU time. Only a cut that crosses the 1.5-refresh step, about 4 ms, or that removes PSRAM traffic itself, moves `p4`'s drawn fps.

The change was not landed: it was not simpler (+57/−19 lines, +2.9 KB image). The patch is kept in the session scratchpad.

### nikola-j — 2026-11-18

**2026-11-18, overnight.** Landed on dev and through a clean four-board pass at 9b2a56f33 (numbers in #66's comment of today):
- **Done:** the Guition S3 20 ms lock (d0ec0b4de), LP RAM on the P4s (9b2a56f33), the 64-bit build guard (3b63270a7).
- **Code landed, waiting for a glass reading:**
  - Notes on the P4s: a closed note's editor handle owed a frame forever, so the list ran its app pass every frame on every tier (e9bbf14b7). A still app's desk window also costs no pass on a frame the desk paints for something else.
  - The home carousel and icons band frame: 8–10% fewer instructions, and 35–40% fewer allocations on the model (ee9edf9a8, c081b8758).
  - The Guition S3 pickers' first frame: the card shows on the first frame, and the open costs 3.8 → 1.4 ms on the model (2f0fc06a8).
  - The desk drag's garbage: 3104 → 112 B a frame (df94a6182).
  - These items stay open until a glass reading of each: Notes idle on both P4s, the T-Deck carousel fling, the S3 pickers' open, and the drag's collect cadence.
- **New, from the same work:**
  - Every popover draws its card on its first frame, in the engine (78b64bb01).
  - Maps grow at three quarters full (13ad7a9ae): 6–9% fewer interpreter instructions, +42–46 KB of live heap per board.
  - Dialogs' first frame is in progress.

### nikola-j — 2026-11-18

**2026-11-18, glass readings of the four overnight items.** All four console boards on 9b2a56f33 (the four-board pass's images, not reflashed), measured after that pass's suite and perf stage. WiFi off except `p4`, where `ssh` held the radio.

| item | board | meter | before | 9b2a56f33 | verdict |
|---|---|---|---|---|---|
| Notes, the list (fresh) | p4 / guition_p4 | painted frames and app passes (`Player.draw` calls) over 6 s idle | every frame ran the pass | 0 / 0 painted, 0 / 0 passes | holds |
| Notes, a note open | p4 / guition_p4 | same | 151 / 111 painted frames in 3 s (#66, 2026-10-21) | 0 / 0 painted, 0 / 0 passes | holds |
| Notes, the list after a note closed | p4 / guition_p4 | same | the closed handle owed a frame forever | 0 / 0 painted, 0 / 0 passes | holds |
| Notes, the desk painting for its wallpaper (`is_animating` forced on the live console), a note open | p4 / guition_p4 | painted frames vs passes over 5 s | a pass on every painted frame | 314 / 172 painted, 0 / 0 passes; the list after a close the same | holds |
| control: 5 keys into the open note | p4 / guition_p4 | same | | 5 painted, 5 passes on each | the counter counts |
| the loop with Notes open, idle | p4 / guition_p4 | LOOP `ms=` under PERF DIAG | the desk with no app: 1.7 / 1.6 ms (same session) | 2.3–2.8 / 2.1–2.5 ms, 0 drawn fps | +0.6 ms a loop frame for an idle app |
| T-Deck carousel fling: frames until idle | tdeck | `p4_bench.py --home`, painted-frame median / p90 / max | 29 → 30 ms (the refactor) | 16 frames, 27 / 27 / 31 ms | 3 ms under the refactor's number |
| T-Deck five short flicks | tdeck | same | 29 → 30 ms | 187 frames, 26 / 28 / 31 ms | 4 ms under |
| Guition S3 sprite pickers open | guition_s3 | `shell_bench.py --only more`, then the same open 5 times with each painted frame in order | 3 frames, median 262, max 443 ms (#202, 2026-10-22) | 3 frames, **44**, 29, 21 ms (94 ms in all), identical over 5 opens; idle after: 0 painted | first frame 44 ms |
| window drag's collector | p4 | `drag 900 6` (19.7 s) under PERF DIAG, `gc=` per sample, `gc.mem_alloc()` across it | a 100 ms collect about every 7 s; ~3.4 KB of garbage a frame | 0 collections in 19.7 s; 46 fps, LOOP 21.5 ms; the heap grew 206,400 B over 900 frames, 229 B a frame | holds |
| window drag's collector | guition_p4 | `drag 600 6` (18.2 s), same | same | 0 collections in 18.2 s; 33 fps, LOOP 29.9 ms; 138,496 B over 600 frames, 231 B a frame | holds |

- The drag's heap growth includes the PERF and LOOP lines written under PERF DIAG and the two reads around it, so the drag itself makes at most the 230 B a frame measured here (112 B on the model). At that rate, about 10 KB/s on `p4`, the heap headroom the old 7 s cadence implied lasts about 100 s of dragging.
- The idle Notes loop on `guition_p4` caught one 116 ms collection in the window after a note closed; that is the close's save, not the idle.
- The picker card on the first frame is timed here, not imaged: a shot is taken between frames, after the open has settled.
- Ticked in the body: Notes on both P4s, the Guition S3 pickers' first frame, the T-Deck carousel fling and flicks, and the drag's 100 ms collect. Not measured here: the home icons' vertical scroll.

### nikola-j — 2026-11-18

Landed on dev (cd7ad8cf6, 35b169858): a dialog shows its card on the frame that opens it in every app, as popovers do since 78b64bb01; and the delete confirmation over the handheld home no longer repaints an identical frame each frame while it stands (`HomeHints._band_owed`, `tests/test_home_under_dialog.py`). The repeated frame right after any open is a separate fix, in progress. db001c05a regenerates the perf and image ledgers from the four-board pass at 9b2a56f33.

### nikola-j — 2026-11-18

**`p4` window drag, 2026-11-18** (branch `p4drag`, in preflight; one `tools/board.py pass p4` at its tip: 120 passed, 2 skipped, 0 failed)

`drag 311 6` under PERF DIAG, 4 interleaved rounds per variant in one image, window reset to 405,120 before each run:

| variant | fps | LOOP ms | `frame=` | `present=` |
|---|---|---|---|---|
| before | 46.0 | 21.4 | 19.3 | 1.3 |
| + corner-box pixels through their row's tables | 46.9 | 21.4 | 18.5 | 2.1 |
| + the restore leaves the caster's body on its shadow rows to the window | 49.0 | 20.3 | 17.7 | 1.9 |

- The fused shadows+restore is PSRAM-bound, not CPU-bound: about 0.65 µs per cache line touched, about 36K pixels per frame. It costs about 6.2 ms after both commits.
- What remains per frame: window chrome 2.0 ms, Python in `_draw_app_window` 1.6, the windows layer's Python 1.5, `ws.frame` glue 1.75, `handle_input` 0.76, backdrop 0.7, `_blit_backdrop_cache` 0.5, `_needs_redraw` 0.33, `_desk_clock` 0.16–0.27.
- The ≤15.6 ms target is not reached. What's left is scattered Python trims of a few hundred µs each, or structural changes (chrome stamped by the PPA).
- Measuring trap: `drag N 6` leaves the window about 54 px further right after each run unless N−1 ≡ 10 or 30 (mod 40). A half-off-screen window reads up to 63 fps.

**The beam-racing probe** (nothing committed):
- Beam position is readable, line-accurate, from DW-GDMA channel 0's source address (`0x50081100`).
- The restore is equally read- and write-bound: a 512 KB copy takes 11.1 ms, a fill 5.4 ms, and writes allocate their line.
- One buffer gave 55 fps against 49, but frame work fell only 0.35 ms. The gain is the removed refresh wait, and it tears on every frame: the beam moves 265–290 lines during the ~6 ms shadow pass.
- Tear-free would need the damaged band (~362 KB) composed off-glass, which is a compositor rewrite for 0.35 ms. Not pursued. The internal-RAM strip idea is the same family, and the write side is not the bound.

128-byte L2 line: `sdkconfig.board` warns it breaks ESP-Hosted SDIO TX alignment (EHM-250). That needs checking before any A/B.

### nikola-j — 2026-11-18

**Flash writes during play, 2026-11-18** (`tdeck` and `p4` at ec662a5b4; a scratch cart with looping 4-channel music, 200 pmem cells changing every frame; each save runs in the frame tail where the Player's periodic flush runs; audio loss = wall time minus the feeder's frames written over 0.9 s, about ±7 ms noise)

Both units keep the store on the SD card, so a save is three FAT writes (`.publish` marker, `.bak`, file) on the VM's task (core 1), inside the frame.

| board | what | write ms | worst frame ms | audio lost |
|---|---|---|---|---|
| tdeck | periodic pmem flush (the Player's path, every 60 s while dirty) | – | 204–214 (frame 26 ms) | none |
| tdeck | settings write (8 KB) | 183 | 234–240 | none |
| tdeck | 16 KB atomic save, internal flash | 646 | 699–719 | none |
| p4 | periodic pmem flush | – | 65–67 | none |
| p4 | settings write (9 KB) | 59 | 77–78 | none |
| p4 | pmem-sized atomic save, internal flash | 128 | 150–154 | 14–54 ms |
| p4 | 16 KB atomic save, internal flash | 744 | 766–780 | 170–233 ms |

- A save stalls the frame on both boards: about 6 frames on the T-Deck and 1–2 drawn frames on the P4, once a minute while a cart keeps changing its pmem.
- Card saves never cost audio. Internal-flash writes drop audio on the P4 only; its feeder runs on core 0, opposite the writer, and the I2S ISR is not IRAM-safe.
- `moy_audio.stats()[2]` (the underrun counter) read 0 through those dropouts: its ISR can't run while the cache is off, so it can't see a flash-caused loss.
- Splitting the save over two frames (`_write_atomic_steps`) cut the worst frame (T-Deck 207 → 152 ms) but put two long frames back to back and raised the total. Not committed.
- The periodic flush saves `ws.run.project.pmem` only; a Lua cart's C-side pmem is copied back at close (`moycore_glue.flush_pmem`), so a Lua cart probably gets no in-play periodic save.

Open: when the in-play flush runs (it trades power-loss durability against the hitch), and whether a card-less P4 needs `CONFIG_I2S_ISR_IRAM_SAFE`.

### nikola-j — 2026-11-18

**128-byte L2 line, 2026-11-18: not safe at today's pins** (read of the code and upstream, no glass)

- **ESP-Hosted 2.12.12** (our pin, `tools/esp32_build_lib.sh`) hard-codes 64-byte transport buffers. With `MEMPOOL_PREFER_SPIRAM` they land in PSRAM, and IDF's SDMMC rejects a buffer misaligned to a 128-byte line (`ESP_ERR_INVALID_ARG`, "Failed to send data: 258"). Our `TRANSPORT_RESTART_ON_FAILURE=y` turns that into a reboot under Wi-Fi load. Upstream: esp-hosted-mcu #219 (EHM-250) and #252. Fixed in **v2.13.0** (7a5af6ea). The C6 slave can stay as it is.
- **Our own code assumes 64 bytes:** `native/p4/moy_ppa/modmoy_ppa.c`'s strict `esp_cache_msync` sites go unchecked. At 128 the sync is refused and the DMA goes ahead, which silently corrupts pixels. `moy_alloc` aligns PSRAM to 64 without `MALLOC_CAP_CACHE_ALIGNED`.
- **A bug at any line size:** `modmoy_ppa.c:775` passes `DIR_M2C | FLAG_UNALIGNED`, which IDF 5.5.6 always rejects, so the `rotate_bounce` fallback's invalidate never ran.
- **The Guition P4's 1600-byte rows are not whole 128-byte lines,** so its rotated compositor would need rework. That is out of scope (owner, 2026-11-18).
- No other IDF component at v5.5.6 has a known 128-byte problem: they all read the line size at run time.

**Next:** one line-size constant, the `:775` fix and checked syncs, and cache-aligned allocations. This must compile to identical code at 64 bytes. Then an A/B on `p4` only: hosted bumped to 2.13.1, `CONFIG_CACHE_L2_CACHE_LINE_128B=y`, and a Wi-Fi soak with restart-on-failure off.

### nikola-j — 2026-11-18

**Longest cache sync vs audio, 2026-11-18** (`p4`; an instrumented build that wrapped every `esp_cache_msync` with `--wrap`, not committed; audio loss = wall time minus the feeder's frames written, about ±10 ms per window)

| call site | core | size at max | max | mean |
|---|---|---|---|---|
| `moy_dsi_show` (full framebuffer, C2M) | 1 | 1,228,800 B | 306 µs (drag), 279 µs (open/close) | 89 µs a frame |
| `i2s_channel_write` (the feeder's 2 KB sync) | 0 | 2,048 B | 180 µs | 6.5 µs |
| IDF PPA `ppa_do_scale_rotate_mirror` | 1 | 246,642 B | 176 µs | 10 µs |
| `srm_do` | 1 | 620,544 B | 89 µs | 49 µs |

- Window-sized PPA copies (`moy_ppa_copy`, `fbcpy`) never went over 25 µs. The longest sync is the full-framebuffer present, not a block copy.
- No audio was lost during drag, open/close or idle: every window sat in the same ±10 ms band, including 40 s drags, where 0.6 ms/s would show as about 24 ms.
- The worst stall (about 0.3 ms with interrupts masked) is about 75× under even the shallow 23 ms ring.
- A ranged sync in `show()` saves at most about 89 µs a frame. Not pursued (sub-millisecond).

### nikola-j — 2026-11-18

**128-byte L2 line A/B on the Waveshare `p4` (2026-11-18): keep 64.**

The 64-byte line is the dev image at e150dc2f5 (landed: the PPA, the rotate alignment and PSRAM allocations now follow `CONFIG_CACHE_L2_CACHE_LINE_SIZE`; `tools/board.py pass p4 guition_p4` passed 120/2/0 and 111/1/0). The 128-byte image is the same tree with `CONFIG_CACHE_L2_CACHE_LINE_128B=y`. There were six fresh-flash rounds, interleaved 128/64, with the radio down while measuring.

| row (median of 3 rounds) | 64 | 128 | Δ |
|---|---|---|---|
| drag 311 6, frame ms | 20.65 | 21.4 | +0.75 (−2 fps) |
| window drag (perf stage), frame ms | 20.48 | 21.40 | +0.92 |
| desk idle loop, ms | 1.80 | 2.40 | +0.60 |
| Brick Siege, frame ms | 21.59 | 23.24 | +1.65 (−5 fps) |
| Brick Siege Lua, frame ms | 12.49 | 12.64 | +0.15 |
| Hop Quest, frame ms | 19.10 | 18.80 | −0.30 |
| Sky Run, frame ms | 18.50 | 18.30 | −0.20 |
| Letter Blitz, frame ms | 21.83 | 21.14 | −0.69 |
| Star Catcher (capped 62.5), frame ms | 12.60 | 16.15 | +3.55 |
| Jet Teapot uncapped, frame ms | 27.28 | 25.21 | −2.07 (+2.6 fps) |

There were no PPA or alignment errors at 128 with the radio off. With the radio on, ESP-Hosted 2.12.12 fails every SDIO send (`sdio_write_task: Failed to send data: 258`, `Unrecoverable host sdio state`), with 28–50% ping loss. That is EHM-250, reproduced. At 64 the loss is 0%.

If a P4 ever moves to 128, `device/p4_canvas.py`'s snapshot offset `(n + 191) & ~63` has to round to the configured line first. On the rotated Guition it would overwrite the start of the patch picture.

### nikola-j — 2026-11-19

On dev (b271fe59d): a native live wallpaper's frame is scaled from its screen slot instead of copied into the game canvas. Waveshare P4, wallpaper tick including the 1024×600 cover scale: Sakura C 31.98 → 27.87 ms, Python Sakura 30.2 ms; frames byte-identical. The cover scale itself (19–21 ms a tick) is the next cost; a worker is measuring it through the crisp composite (CPU expands into SRAM bands, the PPA ships them 1:1, byte-exact; the PPA's own scaler is bilinear and would change the pixels).
