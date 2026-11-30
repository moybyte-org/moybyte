# #202 — Board port kit: make board N+1 cheap (Guition S3 + Guition P4)

- **State:** CLOSED
- **Labels:** tracker, maturity:spec, area:hardware, area:tooling
- **Author:** nikola-j
- **Created:** 2026-08-17
- **Updated:** 2026-10-22
- **Closed:** 2026-08-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/202

## Description

The successor to #161, opened the day it closed: #161 made a board's *staging* data; this tracker is about making a board's *port* cheap, because two boards are named and the remaining bill is measured (~400 lines of copied frame loop + hand-written Makefile/CI plumbing per board).

**Direction doc: `docs/board_ports_2026-08.md`** — the lineup, the per-board bill, the phases, and the declines (no registry/ABI, no codegen, per PURR's own post-mortems). This issue is the living status; the doc holds the reasoning.

## The lineup

- **Guition JC1060P470-class (P4 + C6, 1024×600 DSI touch)** — the COST path (~$33–37 vs the Waveshare 7B's ~$80; `biz` bom_pricing says the $100 retail floor needs it as the electronics core). A **variant port** of the shipped P4: same chip, same C6-over-SDIO, same resolution class. Its job is to prove variants are cheap. (#12 evaluated it in June and was closed by buying the Waveshare; the price argument never went away.)
- **Guition JC3248W535 (S3, 3.5" 320×480 QSPI AXS15231B, touch on the same chip)** — a **new port class**: QSPI panel (not `moy_lcd`'s ST7789-over-SPI), touch-only input (no keyboard/trackball), portrait 320×480 on the fullscreen tier. A working pin map + sdkconfig already exists in the owner's ESPHome config (`Work/esphome/JC3248W535.yaml`); pins verified, tuning NOT (it runs a 64B cache line — our T-Deck's on-glass verdict was 32B for the GDMA handoff; A/B per board).

## Phases

- [x] **A — plumbing as data**: `[flash]`/`[monitor]` in board.toml (offset/baud/otadata/mode), Makefile pattern rules + CI matrix legs and cache keys derived from the board list. Pays twice on arrival.
- [x] **B — the frame-loop spine**: a shared `FrameLoop` owning the invariant ORDER (begin → inputs → dev channel → idle tick → pointer → present → frame → tail → pace); boards supply `poll_input()`/`present()`/`tail()` hooks. Revisits #161's decline deliberately — the 2026-08-17 dev-channel/IdleBlank unification deleted a third of both loop middles, and both boards now carry on-glass suites, which are the migration gate: **both suites green on flashed hardware or the extraction reverts.** Without this, the Guition P4's `moy_runtime.py` is a ~95% copy of the Waveshare's 460 lines.
- [x] **C — drivers promoted on demand** (rule: on the SECOND consumer, never earlier): GT911 core + per-board params when the Guition P4 confirms its touch; AXS15231 lands directly in `device/` (new code starts shared); the QSPI panel's share-or-stand-alone call is made ON HARDWARE (moy_lcd's value is the band/bounce/kick-pump-drain machinery, not the ST7789 init table).
- [x] **D — the port checklist** written into the doc after the first Guition walks it (six self-terminating bring-up stages, board.toml at stage 2, the board's on-glass suite as stage 6's exit).

## What the S3 board stresses (worth knowing before bring-up)

- `moybyte/input.py` fuses InputState with the T-Deck keyboard matrix — a touch-only board needs the core separable (split as the port needs it).
- First fullscreen-tier board where system canvas (320×480) ≠ game canvas (320×240 at 1:1 width) — #39's machinery exists; the board's suite pins it.
- Backlight is PWM (GPIO1) — `set_backlight` grows a duty or stays binary; owner call.

## Comments (21)

### nikola-j — 2026-08-17

All four phases landed on `dev` on 2026-08-17 (`ca4c628` A, `480e9ba` C, `c5700fe` B+D), plus the pre-A dedup finishers the plan named (`a5b0e9b` ticks, `556ec30` one make_api):

- **A** — `[flash]`/`[monitor]` in both board.tomls, `tools/board_flash.py`, two-line Makefile targets, CI matrix as one include-row per board. The per-board fact this kills bit the same day it became data: otadata at 0x1d000 (T-Deck) vs 0xd000 (P4).
- **B** — `device_boot.FrameLoop` owns the invariant order; boards supply `poll_inputs`/`present`/`tail`/`account` hooks. Order pinned by host tests; the placement pins (OTA confirm from the loop, pump driven once) inverted to match.
- **C** — `device/gt911.py`: the register map + the hold/stale/bound no-news contract, one copy (the second-consumer rule was satisfied all along — both boards carry GT911). Driver merge deliberately deferred to the Guition P4; the T-Deck's #74 machinery and the P4's simplicity are real hardware differences.
- **D** — the six-stage port checklist is in the doc, drafted from the T-Deck port; the first Guition validates it in place.

**And the nets earned their keep mid-arc:** a staged-constant deletion (`_GATE_SEQ`) broke `make_spr_gate` — every cart start — while BOTH on-glass suites stayed green, because neither ran a cart. The host pyflakes net caught it on the first build-staged tree; both suites now carry `test_a_cart_runs_and_exits`.

**Verification state:** full host suite 2305/0; both boards built clean on the new spine; T-Deck passed its suite 8/8 on the pre-fix FrameLoop image; the `_GATE_SEQ`-fixed images are building/flashing now — the final extended-suite runs on both boards land next, and this issue gets one more comment with the verdict.

Remaining here: the Guition bring-ups themselves (stage 0 onward per the checklist), the QSPI panel share-or-stand-alone call ON HARDWARE, AXS15231 as a shared driver, and the input-contract split when the touch-only S3 needs it.

### nikola-j — 2026-08-17

**On-glass verdict, closing the loop on the phase summary above:**

- **P4: 25/25** (115s) on the fully-unified image — FrameLoop, one make_api, gt911 core, ticks, DevChannel, flashed through the board.toml-driven `board_flash.py` path. Includes the new `test_a_cart_runs_and_exits` (the blind-spot closer) and the full RSA verifier/tamper family.
- **T-Deck: 9/9** on the same firmware lineage (its own suite + cart test), flashed through the same declared path.
- Two hardware facts surfaced and were fixed/recorded on the way: the shared dev channel's per-frame drain exposed that a **UART stdin ring (~256B, no flow control) overflows under one-burst long writes** — the harness now paces long lines (96B/40ms; the old device readline had been masking this by draining continuously) — and **opening the P4's CH343 port reboots the board**, so bare probes right after open measure a booting console. Both are in CLAUDE.md's harness gotchas and `P4Board`'s comments.

Phases A–D are done and verified end to end. What remains on this tracker is the Guition bring-ups themselves.

### nikola-j — 2026-08-18

**Guition JC3248W535 bring-up: the console is on the glass** (2026-08-18, overnight session; commit `c438f54` on dev — the port kit's first walk of its own checklist, stages 0→6 in one night).

- **Stage 0**: skeleton provisioned entirely through the kit — board.toml (staging + flash facts), build.sh over `esp32_build_lib.sh` (patch ladder: REPR_C + native-code-free only), CI matrix row, site BOARDS row, tripwire-table rows. Host suite 2321/0 with the board in the closure/board-toml/service-parity suites.
- **Stage 1 (panel)**: `native/moy_axs` — the share-or-stand-alone call went **stand-alone C, shared design**: the AXS15231B's QSPI protocol wants the whole frame under ONE CS assertion behind a 4-byte opcode header, which is structurally opposite to esp_lcd's per-call CS cycling, so the module drives spi_master raw; moy_lcd's band/bounce/kick-pump-drain machinery transferred verbatim (48-row bands, 2 internal-SRAM bounce slots, post_cb ISR counter). **First light on the first build.** Flush 19.4ms/frame (51.6fps ceiling), pump 5.4ms CPU / 1.1ms idle / **1.1ms blocked** — the overlap works; 0 timeouts, 0 queue errors. Init provenance: ESPHome's AXS15231 model + DCS tail (the owner's working config on this exact glass).
- **Stage 2 (touch, half)**: `device/axs_touch.py` (shared, per Phase C; rides gt911.HeldPoint). The controller answers at 0x3B and reports no-touch correctly. **Calibration needs a finger**: knobs are the ESPHome-derived identity guess; run `guition_smoke.touch()` and bake the winners.
- **Stage 6 (console)**: boots to the desktop (`MODE="desktop"` shipped), first frame 270ms, 34 carts seeded to /moy/carts, OTA `marked app valid (slot ota_0)`. **`tests/test_guition_on_glass.py` 10/10** — state shape, the 320×480-system/320×240-game viewport seam `(0, 120, 1)` (the checklist's predicted novelty, carried by existing SystemCanvas + composite_game with zero new shared code), swipes through the real pointer feed, **Star Catcher ~28fps (Python)** and **Sakura Lua ~24fps (moycore)** both run + exit, idle blank/wake, mem.

**Checklist corrections learned**: none structural — the kit held. The one addition worth writing into the doc: a touch-only fullscreen board needs a **game-exit gesture decision** at stage 6 (no BACKSPACE to hold; tools keep the bar's context-X but games hide the bar), which the checklist doesn't currently name.

**Open on this board**: eyes on the glass (orientation/colors/checker — unverified, owner asleep), the touch calibration pass, SD (stage 4 — TF slot pins unverified), audio (stage 5 — amp/pins unverified), backlight PWM dimming (owner call), the exit gesture above, and one anomaly on file: a single `frame error: 'NoneType' object isn't iterable` on the first-ever cart exit of the first seeded session, never reproduced since; `_frame_error` now prints the full traceback so a recurrence names its line.

### nikola-j — 2026-08-18

**Guition day two: the glass answered back** (commit `3b816fb` on dev, on top of last night's `02733c6`). Three hardware verdicts, none visible to a compile:

1. **The AXS15231B discards memory writes until CASET/RASET have been armed.** First light's 'coloured static' was power-on GRAM noise under a fully-successful flush; arming the window live over the dev channel fixed it with no other change. `moy_axs` arms the window at every kick now.
2. **MADCTL MV is dead on this glass** — 0x60 (Arduino_GFX's landscape value) and 0x20 (MV alone) both scramble the write path, 0x00 stays clean; matches the LVGL-forum reports, contradicts the Arduino_GFX driver that writes the bit. The owner wanted landscape, so the console is **480×320 with the 90° rotation in the band copy**: the memcpy became a rotate-gather whose outer loop keeps every PSRAM read sequential (same read traffic as before) while the scattered writes land in the uncached SRAM bounce for free. `set_rot(0|1)` is the direction knob; rot 0 confirmed upright; touch mapping (SWAP_XY+FLIP_X) **calibrated** — corner taps land under the finger.
3. **Touch has two failure modes that present identically** (both recorded in `device/axs_touch.py`): a *second* `machine.I2C(0)` instance reads constant bytes while the driver's first instance works (a probe artifact that briefly built a wedged-chip theory — never diagnose touch with a side probe, go through the live console's own object), and a **boot race** where the ctor's single probe read loses and availability latched dead for the session (cured by power cycling, which is what made it look like hardware). The ctor retries now, poll() re-probes every ~2s, and a constant-byte streak is named on serial after ~5s.

**Measured, named, not fixed** — the kinetic-scroll hiccup: the first repaint at a gesture transition bills ~80–84ms (steady drag frames 27ms, fling shift frames ~0ms at 60fps, and no gc — the heap never jumps), i.e. the #113 retained-ring's full-paints-before-shift cost at 480×320. Lever: the launcher first-paint diet.

On-glass suite re-passed **10/10** on the landscape console; host suite 2321/0. Owner reports it feels smoother than the T-Deck. **Rising priority from lived pain**: the touch-only game-exit gesture — the owner entered a cart and had to power-cycle to leave.

### nikola-j — 2026-08-18

**The BLE keyboard is a shared driver now** (`0313053` on dev). Phase C's second-consumer rule fired: `p4_ble_keyboard.py` → `device/ble_keyboard.py`, both board.tomls stage it, the Guition wires it (construct after the cart load, `keyboard=` into the core wiring, poll before begin_frame, `bt` dev-channel extra). The `moy_ble_hid` fast-path usermod stays P4-local — it exists because the P4's NimBLE-over-SDIO hop measured slow *there*; whether the S3's on-chip radio needs it is an unmeasured question, and the driver's guarded import means absence = the ordinary path.

On the Guition's glass: radio up in the shipped image, `bt scan` runs. A paired keyboard also gives the board its first game-exit path (hold-BACKSPACE through the shared console, unmodified); the touch-only gesture stays open here for keyboard-less use.

**And the touch-wedge mystery closed itself during verification**: the axs_touch constant-byte detector fired on its first flight and named the real trigger — **a cable flash (esptool's reset sequence) is what wedges the AXS touch MCU**, through the driver's own first instance. Retroactively explains the original dead-touch episode. Operational rule: every Guition cable flash costs one power cycle before touch answers (the board says so on serial now); OTA installs shouldn't, since the panel never loses power. Open here: an I2C-level un-wedge (display-path SWRESET does not clear it).

Also open from today, hardware direction: the owner wants this as a pocket device — the board takes a 1S LiPo on its JST1.25 connector (onboard IP5306-class charger; polarity check first per the community), battery voltage is on GPIO5 through a ~1.72 divider, so the bar's battery icon can go real once a cell arrives.

### nikola-j — 2026-08-18

**The wedge question is CLOSED — there is no software un-wedge, and now we know why.** Investigated on the live wedged unit (owner away, board conveniently stuck):

- **Panel-real**: bit-banged SoftI2C on the same pins reads the same constant bytes → the S3's I2C peripheral is exonerated.
- **No reset path**: the AXS15231B datasheet gives the touch 8051 exactly one reset — the **RSTN pin** (5ms pulse, points after 200ms), which the JC3248W535 ties to its power-on circuit, not a GPIO. Empirically eliminated on the wedged unit: display SWRESET + full re-init, I2C SWRESET to 0x3B, I2C general-call reset, display sleep/wake cycling, 8- and 14-byte read variants. Only a power drain restarts it.
- **Mechanism** (consistent, unproven): download mode floats the QSPI pins, the bridge parses noise as commands, the shared touch MCU crashes — same insult class as the MV experiments that produced wedge #1.
- **Operational rule**, now in the driver docstring + board README: **cable flash → unplug → count to ten → replug.** OTA never cuts panel power and never wedges. The driver announces the wedge on serial (~5s) so it can't masquerade as an untouched screen.

Commit `5aee5df` on dev. The board is currently running the desktop with a wedged touch, waiting for the owner's replug.

### nikola-j — 2026-08-18

**PSRAM/flash 120MHz: A/B'd on the Guition's glass, 120 wins everywhere** (`da7e388` on dev). Identical image, only the MSPI profile differing (the 80M build kept as the control): Star Catcher 24→30fps (now at the default 30fps game cap), Sakura Lua 21→27fps, band-pump CPU 9.6→7.3ms/frame, SPI starvation 3.3→0.7ms, scripted-swipe transition spikes 84→~70ms, steady drag frames ~30→25ms. The control run also priced the landscape rotation honestly: ~4ms/frame at 80MHz, roughly halved net at 120. One divergence from the T-Deck recorded in the sdkconfig prose: this board's flash is DIO, not octal — IDF 5.5.1 carries the DIO@120M timing config and the board runs it. Same temperature-drift risk the T-Deck accepted; the revert is one sdkconfig block, and the #169 vendor-gate patch rides this board's build ladder now.

### nikola-j — 2026-08-18

**Correction + the real per-frame gap, surfaced by the owner's T-Deck numbers.** My 120MHz verdict said Star Catcher reached 'the 30fps game cap' — wrong: FPS_GOVERNOR ships OFF (uncapped is the default, owner-affirmed again today: no declared fps = 60, the 30-lock stays FRAMESKIP/governor business), so ~30 was just the cart's natural rate at 33ms frames. The misleading frame_cap_fps docstring that caused the misread is fixed (`b0ee584`).

**The honest headline instead**: the Guition runs the same undeclared carts at roughly HALF the T-Deck's rate — Star Catcher ~30 vs 60, Sakura Lua ~27 vs 50 — on the same CPU at the same 240MHz with the same 120MHz PSRAM now. The delta is this board's structural per-frame extras: the game→system composite the T-Deck doesn't pay (its system canvas IS the game canvas; here every game frame blits 320×240 into the 480×320 root + bezels), a 2× flush byte count, and the rotate-gather sharing the CPU with the render. That ~16ms/frame gap is this board's #66-style ledger item; candidate levers, unmeasured: folding the composite into the rotate's band source (the #190 fold's cousin — the rotate already reads every pixel, it could read the game canvas directly for the viewport bands), and the launcher first-paint diet from the scroll-hiccup finding.

### nikola-j — 2026-08-18

**The game fold shipped on the Guition** (`256aa10` on dev) — the ledger's predicted lever, landed and proven:

- On a play frame the root fb is now **neither written by the composite nor read by the pump**: `moy_axs` synthesizes each bounce band as bezels + game pixels straight from the scratch snapshot `blit_game` already takes. Half the per-frame PSRAM traffic.
- **Zero new shared code** — the T-Deck's #190 plumbing (blit_game's fold probe, the scratch, console.py's `_fold_live` disarm walk) drives it verbatim; the board glue answers the probe and falls back to an in-place composite for scale>1 views.
- **Pixel-proven blind**: `moy_axs.fold_test` synthesizes every band both ways on-device (fold-from-game vs rotate-from-reference) — **0 mismatched bytes**. `fold_stats` climbs every play frame; disarm writes the skipped composite back in C.
- **Measured**: Star Catcher 30→35fps, Sakura Lua 27→30fps. Cumulative tonight vs the 80MHz bring-up baseline: **24→35 (+46%)** and **21→30 (+43%)**. On-glass suite 10/10 with the fold live.
- Bonus verification nobody planned: a nearby BLE keyboard **paired itself mid-measurement** ("Moybyte BLE keyboard ready") — the promoted shared driver works end-to-end on this board's on-chip radio.

Remaining gap vs the T-Deck (60/50 on the same carts): the pump's ~10ms CPU share now dominates — **pump-on-core-1** is the next strategic lever, tracked here.

### nikola-j — 2026-08-18

**The game window shipped** (`d709ac5` on dev) — the owner looked at the fold numbers and said the thing that mattered: *'it doesn't move double the pixels, since it has banding around each game.'* Right — the bezels are static and GRAM persists, so steady play frames now arm CASET/RASET to the game's physical rect (240×320, 8-aligned) and ship **the game alone**: the T-Deck's exact payload at a quarter of this bus's full-frame time. First folded flush lays the bezels; any disarm/rot/geometry change re-lays them.

- **Pixel-proven blind, both passes**: `fold_test` now checks full-frame AND game-window synthesis against the reference — 0 mismatched bytes.
- **fold_stats**: 311 of 312 folded flushes windowed (the 1 = bezel-laying).
- **Measured**: Star Catcher 35→**42fps**, Sakura Lua 30→**34fps**. The evening's full ladder (80MHz bring-up → 120MHz MSPI → fold → window): **24→30→35→42** and **21→27→30→34**. Busy 23ms/28ms.
- Suites: on-glass 10/10, host 2321/0.

Follow-ups recorded: SPI idle rose to ~4ms with the small bands (slot/pacing tuning would claw back some flush wall), and pump-on-core-1 stays the strategic lever for the CPU residual. The T-Deck gap is now 42 vs 60 on Star Catcher — from 24 this morning.

### nikola-j — 2026-08-18

**The scroll-feel arc closed** (`dd49d43` + `7d8763f` on dev). The Guition's drag-hang-then-phantom-fling is fixed and owner-verdicted *'perfect, looks better than tdeck'*: the controller streams ~55-60Hz while touched and its constant-byte idle filler IS the lift signal — the driver now believes a lift after 90ms (not the GT911's 400) and glides the pointer through the release window on its measured velocity (shared `gt911.HeldPoint` opt-in, born in axs_touch and promoted same-day).

Recorded verdicts from the same arc: the day's **'wedge' never existed** (every constant-byte proof had sampled an untouched glass — the false-alarm detector is retired, the boot-race retry stands, and the lesson 'never diagnose with a side probe' is in the driver docstring); the **T-Deck A/B of the glide is DECLINED** (three variants rippled slow drags — its stalled reads deliver 20-45ms-old positions, which no display-side smoothing fully hides; its lever remains #74's stall reduction); the **P4 doesn't need it** (no gaps to glide). GPIO3 confirmed as the Guition's touch INT (pulses touched, silent after lift) — the recorded lever if release latency ever needs to go under 90ms.

### nikola-j — 2026-08-18

**Pump-on-core-1 shipped — and it is a core-0 feeder** (`d4ad969` on dev). The ledger's recorded strategic lever, landed and measured: MicroPython's VM task is pinned to **core 1** on this port (`mphalport.h MP_TASK_COREID`), so the free core was 0 — shared with the mostly-idle WiFi/BT stacks.

- **What moved**: the WHOLE flush. `moy_axs` grows a FreeRTOS task pinned to core 0 (prio 12, below BT/WiFi; the two bounce slots absorb a radio burst) that owns bus acquire → CASET/RASET → pixel header → band synthesis+queueing → tail wait → retrieval → release, woken per band by the done-ISR — itself pinned to core 0 via `spi_bus_config_t.isr_cpu_id`. MP-side `kick()` shrinks to bookkeeping + a semaphore give (microseconds), `drain()` to a GIL-released wait, `pump()` to a kept no-op; `guition_panel` retires the 2ms soft pump timer and the DeviceCanvas draw-op pokes (tdeck_panel keeps both — moy_lcd still feeds from the VM core). `fold_fence` now waits for **synthesis**-complete rather than the full drain — strictly earlier, and the only window the scratch needs.
- **Why it was worth ~15ms of headroom**: the feed billed ~6.6ms of pump CPU to every frame AND starved whenever the VM sat inside a long native call (a moycore tick pumps nothing — soft timers fire between bytecodes), holding the flush wall at 12.4ms against a 7.7ms game-window transfer.
- **Measured** (same session, same window, uncapped): Star Catcher **38→53fps**, Sakura Lua **33→43fps**. MP-side flush block **0ms**, SPI starvation **0µs** (was ~4ms), flush wall 9.4ms. The full evening ladder is now 80MHz bring-up 24/21 → 120MHz MSPI 30/27 → fold 35/30 → game window 42/34 → **feeder 53/43**.
- **Proven**: `fold_test` **0 mismatched bytes** under the feeder (both passes); on-glass suite **10/10**; **0 timeouts / 0 tx errors** over a 5,000-flush soak; host suite 2322/0.
- **Three build traps recorded in the C** for the next board that grows a task: `xTaskCreatePinnedToCore`'s public declaration lives in `freertos/idf_additions.h`; `portYIELD_FROM_ISR`'s ARG form expands an IDF trace hook the MP include order never defines (empty default supplied); and `FREERTOS_HZ=100` makes `pdMS_TO_TICKS(5)` **zero ticks** — the notify-wait backstops are raw ticks.

Remaining gap to the T-Deck (60/50): the VM core's own frame — cart logic+render plus the composite snapshot. Recorded next levers: per-cart render diets, and the launcher first-paint diet for the gesture-transition spike (~70-80ms, untouched by the feeder). The board is on the desk running the feeder image now; the cable flash means touch wants its power cycle.

### nikola-j — 2026-08-18

**The owner calls the board PORTED** (2026-08-19 evening). Two closers landed on dev the same session (`ed4a511`, on top of the feeder's `d4ad969`), plus the board's first Bench-cart baseline.

**System chrome at font_scale 2.** At 1× the 3.5″ glass was untappable (owner: "impossible to tap anything"). One constant flips — `moy_runtime.FONT_SCALE 1→2` — and the #39 responsive layouts do the rest, at a combination no tier had run: 480×320@2 is **240×160 font units, narrower than the 320×240 base design**. Verified headlessly on the host demo tour before flashing (layouts hold; the card CHANGE button truncates to "CHANG" — the one cosmetic), then **on-glass suite 10/10 at 2×**. Play rates untouched (51/43fps re-measured) — a game owns the whole canvas; font scale is system chrome only.

**Bench twins, first run on this board** (feeder image, `tools/p4_cart_bench.py --attach` over the dev channel — the tool works unmodified on a third board):

| phase | Bench (Python) | Bench Lua (moycore) |
|---|---|---|
| idle | **62.5fps** / p50 16ms | 55.5 / 18ms |
| logic | 32.2 / 31ms | **45.4 / 22ms** |
| draw | 52.6 / 19ms | 47.6 / 21ms |
| silent scene | 55.5 / 18ms | 55.5 / 18ms |
| sound scene | 55.5 / 18ms | 55.5 / 18ms |

Per-verb best-of-8 µs/op (Py/Lua): cls 3250/3125, map 1031/750, tri 280/155, tline 280/103, sspr 245/90, line 135/36, circ 108/18, print 48/23, rect 21.9/20.6, spr 15.5/15.5, pix 6.8/5.2.

The headline: **the floors match the T-Deck referee** — idle 62.5 p50=16ms is the T-Deck's exact mainline number, scenes 55.5 p50=18ms vs its 18/19, sound ≡ silent — despite the rotate and the composite seam, which is the fold → game window → core-0 feeder chain doing its job. The #66 twin-audit result reproduces cross-board: Lua logic ~2.2× Python, draw paths equal within the clock. Caveats per the ledger's own rule: warm session (not fresh-boot), so treat these as the shape, and re-capture same-shape before any cross-session `--diff`; the Python draw phase's worst=128ms is a one-off GC-class hitch (p99 29ms).

**Still open on this tracker for this board** (ported ≠ finished): SD (stage 4, pins unverified), audio (stage 5), the touch-only game-exit gesture, backlight PWM, the battery icon when a cell arrives — plus the perf tail now named as per-cart render diets and the launcher first-paint diet.

### nikola-j — 2026-08-18

**font_scale 2: built, shipped, and REVERTED the same day on owner verdict** (`685bd22` on dev; the full A/B ran on glass with the owner's eyes on both ends). 1× text reads fine on this panel and 2× "looks bad" — the real problem at 1× was never legibility, it is **tap-target size**, and magnifying every pixel was the wrong lever. The board is back on 1×; on-glass suite 10/10 on the reverted image.

**The design that replaces it — recorded now, deferred until after the UI refactor (owner call):** interactive chrome wants a **minimum physical size (a PPI floor) independent of font scale** — "a smallest icon size, especially in the top bar: it shouldn't follow font size … the menus don't shrink under some PPI." On this glass 480×320 @ 3.5″ is ~165 PPI, so a 16px bar icon is 2.46mm and an 18px bar is 2.77mm — physically smaller than the T-Deck's (143 PPI) on a board that is touch-ONLY.

Seam map from today's audit, so the refactor session starts here instead of re-deriving it:

- **`chrome.Layout` is the single place the geometry lives** — `status_h`/`bar_icon`/`bar_stride` and every bar button rect, plus `set_row_h` (Settings rows), all scale with `fs` today. The shape of the fix is a second scale beside it (`chrome_scale`, cs ≥ fs, default = fs so every existing tier and the frozen `(320,240,1)` `_base` branch stay byte-identical): GEOMETRY reads cs, TEXT stays fs and centers in the taller elements. A board opts in by declaring its panel diagonal; ~4.5mm minimum on a 16px icon puts the Guition at cs 2 while leaving the P4 (fs 2 already ≈ 4.8mm) and the T-Deck (no touch-first claim) unchanged.
- **The bar has THREE draw arms** in `bar_layer.py` (frozen 320×240 module-constant rects, the `_ZONE_*` variants, and the responsive `lay.*` arm) — the first two are baseline-frozen and must not move; only the `lay.*` arm follows cs. Bar text (clock/title) draws at hand-tuned `y=3`-style offsets that would need centering against a cs-tall bar.
- **The Library shelf already models the answer**: resolution-driven with fs-only-as-floors since the 2026-07-12 owner call ("everything is 1x; two resolutions"), and its footer scroll arrows already carry explicit touch-target floors. The shelf is why the launcher was the one surface that felt right at 1×.
- Hit-testing shares the layout rects, so tap targets grow with the geometry for free; the surfaces in scope are the bar, the ≡ system menu, and the Settings rows (the editor symbol palette is a candidate second pass — this board has no keyboard).

One operational note from the arc: `font_scale` is a persisted user setting (Settings can cycle it), and the owner had already cycled the device back to 1 before the verdict — worth remembering that a constructor-default change alone does not move a board whose store disagrees.

### nikola-j — 2026-08-18

**The cable-flash replug rule is RETIRED** (`bc021f1` on dev; owner field data, 2026-08-19). Across every cable flash since bring-up — including three more yesterday for the feeder/font A/B — touch answered **immediately after every one**. The single dead-touch episode was a one-time transient and never recurred, which is exactly what the current `device/axs_touch.py` docstring predicts (the "wedge" probes had all sampled an untouched glass reading idle filler; the one genuinely dead session was the BOOT RACE, since fixed with ctor retries + 2s re-probes).

Operationally: **flash normally, expect touch right away.** If touch is ever dead after a boot, that is a boot-race recurrence worth a serial trace (`axs_touch` re-probes and names it), not a routine cost.

Process note for whoever reads this thread next: the retired rule ("cable flash → unplug → count to ten → replug") lives on in this thread's OLDER comments above, and reading #202 chronologically led an agent to re-instruct replugs twice on 2026-08-19 *after* the code prose had already corrected it. The driver docstring is the authority on this controller's behavior; the thread is the changelog.

### nikola-j — 2026-08-18

**Closing this tracker — the kit mission is complete and the first board through it is done** (owner decisions, 2026-08-20). The record, so nothing needs re-deriving:

**What this tracker shipped:** Phases A–D (flash/CI as board.toml data, the shared FrameLoop, the GT911 core, the six-stage checklist) — verified end-to-end on both existing boards 2026-08-17 — and then the checklist's first real walk: the **Guition JC3248W535, stage 0 → ported in three days** (panel first-light on the first build; landscape + touch calibrated day 2; the fold → game window → core-0 feeder perf ladder 24/21 → **53/43fps**; Bench floors matching the T-Deck referee; OTA confirmed; on-glass suite 10/10 throughout).

**Today's closers on the S3:**
- **Stage 4 DONE — the TF card is the cart store** (`b388cd3`): pins verified on glass (SPI3: CS 10/MOSI 11/SCLK 12/MISO 13), 34 carts seed to `/sd/carts`, no card degrades to the internal store. Two traps recorded at the constants: `machine.SDCard`'s SPI **slot numbers map inverted to host numbers** (slot=2→SPI3; slot=3→SPI2, the panel's bus — ESP_ERR_INVALID_STATE before touching the card, with the failed constructor leaking the sdspi singleton until reboot), and boot serial is dropped until a host attaches, so the mount verdict is readable postmortem via `moy_runtime.SD_STATUS`.
- **Touch-only game-exit gesture: DECLINED** (owner: "we don't support that") — a paired BLE keyboard's hold-BACKSPACE is this board's exit path, through the shared console unmodified.
- **Audio: left untracked** (owner call). For the record, the board *does* have an audio out — a 2-pin JST1.25 speaker connector, I2S per the field guides — amp/pins unverified; revisit if a speaker ever gets plugged in.
- **The PPI chrome-tap floor moved to #203** (it is P4-relevant, not a board tail; deferred until after the UI refactor).
- **The Guition P4 variant port gets a fresh issue when the board arrives** — the doc (`docs/board_ports_2026-08.md`) and its checklist are the starting point, and this thread is the S3 walk's changelog.

Remaining perf niceties (launcher first-paint diet, per-cart render diets) live where perf items live: the #66 ledger's style, measured when someone picks them up. Backlight PWM and the battery icon wait on an owner call and a cell respectively — neither needs a tracker.

### nikola-j — 2026-08-20

**The Guition's first OTA ran on glass (2026-08-20)** — and it surfaced a defect that neither of the other two boards could show.

Chain, end to end over WiFi: manifest fetched from the baked per-board url (`latest-guition_s3.json`, resolved `from_card=False`), **signature verified on-device**, 3,585,936 B downloaded in **62 s (~58 KB/s)**, sha256 verified, installed in **38 s**, booted `ota_1` stamped `unstable / beta 2026-08-20 10:25`, `boot_verdict = ('ok', '0.8 -> beta 2026-08-20 10:25')`, pending marker cleared by the frame-loop healthy confirm. `tests/test_guition_on_glass.py` then passed 10/10 **on the beta** (the earlier 10/10 this session was against stable 0.8, i.e. it validated the shipped console, not the branch).

**The defect: staging headroom.** Nothing in the OTA flow ever deleted the downloaded payload — the only `os.remove` in `moy_ota` was for `pending.json`. That is invisible on the T-Deck (SD card) and the P4 (25 MB vfs), and fatal here:

| | bytes |
|---|---|
| vfs (`0x5E0000`) | 6,160,384 |
| payload | 3,585,936 |
| console's own files | ~2 MB |
| **free for the NEXT download** | **~0.6 MB** |

So this board could take exactly one online update. **The card is not the fix** — `moy_runtime.py` stages internally on purpose (a card pulled mid-stream must never kill an update) and that decision stands. What was wrong is the premise recorded beside it, "the 16MB flash has the room": the *flash* is 16 MB, the *vfs tail* is 6.2 MB.

Fixed in `5abe5cd` by discarding the payload at `finish()`, scoped to `DOWNLOAD_NAME` so an image the owner copied in themselves is never touched, and swallowing a failed unlink (the image is already in the slot; refusing to boot a good install over a stale temp file would be worse). Three ratchets in `tests/test_ota_health.py`; verified on glass on both S3 boards against a real consumed payload.

Two smaller notes from the same session: the touch-only exit path was exercised through the real `Player` on this glass — an 80 ms tap does not exit, a 400 ms hold arms the toast without exiting, a 900 ms hold pops to the launcher (`_HOLD_EXIT_MS` 700). That covers the console half only; the BLE keyboard asserting `home` still needs a finger. And the skin picker persists across reboot here (`outline` → reboot → `outline` → restored to `default`).

### nikola-j — 2026-09-03

Lua carts on this board were dying at start -- every one, conformance scenes included -- with `MemoryError: memory allocation failed, allocating 65536 bytes`: the PICO-8 machine's memory, taken from the MicroPython heap on a cart's first run, after the store scan had fragmented it (120 KB free, 363 after a collect, no contiguous 64 KB either way). Found on 2026-09-03 while verifying the screen palette on glass; the T-Deck squeaked through by luck of layout.

Two commits on `dev`: `6fefe73` makes a cart survive the machine failing (it runs on the shim's Lua lanes); `f3d04d3` makes it not fail, by reserving the 64 KB + 0x4300 in `device_boot.load_carts` **before** the scan, on every board with moycore. Measured here afterwards: `reserved at boot: [65536, 17152]`, Dungeons & Diagrams running with its machine (0x5f10 holds its palette), **62 fps**, `cart_error: None`. The 81 KB is held for the session on all three boards.

Also in `6fefe73`: `tools/p4_conformance.py` can now run on this board (`--board guition_s3`) -- its on-board grab no longer allocates a whole frame, and the port opens with this board's own line state. One scene verified through it; the full 15 have not been run here yet.

### nikola-j — 2026-09-03

Conformance on glass, both S3 boards, 2026-09-03 (`dev @ f3d04d3`, images built from it): **T-Deck 15/15, Guition 15/15**, every core scene pixel-identical to the goldens. Until today the suite had only ever run on the P4, so this is the first time the Xtensa compilation of libmoy + moy_gfx has been checked against SPEC.md §11 at all -- the harness could not attach to an S3 before `6fefe73`.

Timings, `--serve` per board, both in parallel: T-Deck 32 s/scene, Guition **133 s/scene** (1999 s for the run). Almost all of it is `push_cart`'s whole-store rescan after each push, and on the TF card it is four times the T-Deck's. Push all fifteen once and rescan once, or scan only the new folder, and a run is a couple of minutes.

### nikola-j — 2026-10-21

## Baseline before the 2026-10 app/editor restyle (dev 784560e6)

All four boards on one image built from dev `784560e6` in a worktree and flashed with `tools/board.py pass`; every on-glass suite green (tdeck 87 passed / 1 skipped, guition_s3 81 / 1, p4 94 / 1, guition_p4 84 / 1, 0 failed). One run per number, no repeats, WiFi off, boards measured one at a time, each rebooted before its shell run so "after boot" memory is a fresh desk. Nothing was changed for the measurement.

How to read the tables:
- **Shell rows** are `tools/p4_bench.py`'s end-to-end painted-frame meter (the `Bench` class: one sample is a `ws.frame()` that painted; the redraw gate makes an idle frame a no-op, so an idle row reads `0` painted frames, which is the pass, not a miss). `fps@median` is 1000 / median ms of the painted frames. The home, Library and console-mode rows are `p4_bench.py --home` and its default run; the app, Editor, Paint, Notes, system-menu and window-drag rows are the same `Bench` driven over `ws.open_app` / `ws.open_in_editor` / `ws.editor_app.set_tab` and the dev channel's `swipe` and `drag`.
- **PERF diag column**: the gesture repeated for about 5.5 s under `diag 1`, median of the PERF samples (`loop` is frames looped a second; draw and chrome are the console's EMAs of the last painted frame, so at idle they are stale). `wmr/wmw/wms` and `fence/gfence` exist only on the windowed P4 tier; `None` is a field the board's line does not carry, never 0.
- **Notes typing**: the focused editor handle fed one key every 4 frames through a frame wrapper (about 15 keys a second at 60 loop fps); the dev channel has no key injection.
- **Carts**: `tools/p4_perf.py --board B` (shipping fps, diag off) and `--diag` (phases), the default roster.
- **Memory**: `heapcaps` (total, free, largest, low-water) and the python heap after a collect, after boot on the desk and with the Editor open on Star Catcher.

### Guition S3 (`guition_s3`)

Image `784560e6`, build headroom 979 KiB.

**Shell** (painted-frame ms from `tools/p4_bench.py`'s meter; fps@median = 1000/median; 0 painted frames = idle paints zero. PERF diag column = median of PERF samples under `diag 1` while the same gesture repeats for about 5.5 s; `None` = the board has no such field.)

| scenario | painted frames | median ms | p90 ms | max ms | fps@median | top layers (median ms) | PERF diag |
|---|---|---|---|---|---|---|---|
| home / desk idle | 0 | - | - | - | - |  | loop 62 fps, busy 4, draw 16, chrome 16 |
| home: home drag-scroll (slow) | 41 | 40 | 41 | 80 | 25 | launcher 38ms, cursor 0ms | |
| home: fling: frames until idle | 0 | - | - | - | - |  | |
| home: idle after the fling | 0 | - | - | - | - |  | |
| home: five short flicks | 100 | 47 | 49 | 239 | 21 | launcher 45ms, cursor 0ms | |
| home: held-key glide (12 presses right) | 30 | 45 | 82 | 85 | 22 | launcher 43ms, cursor 0ms | |
| home: idle after the glide | 0 | - | - | - | - |  | |
| home: tab switch (x4) | 4 | 77 | 77 | 77 | 12 | launcher 75ms, cursor 0ms | |
| home: home idle, live wallpaper moybyte.ocean_desktop | 51 | 54 | 55 | 55 | 18 | launcher 52ms, cursor 0ms | |
| home: home drag, live wallpaper moybyte.ocean_desktop | 80 | 57 | 60 | 69 | 17 | launcher 55ms, cursor 0ms | |
| Library / console mode: library idle | 0 | - | - | - | - |  | |
| Library / console mode: library drag-scroll  [reference] | 44 | 46 | 49 | 86 | 21 | launcher 44ms, cursor 0ms | |
| Library / console mode: library idle, live wallpaper moybyte.ocean_desktop (desk parked) | 46 | 61 | 61 | 62 | 16 | launcher 59ms, cursor 0ms | |
| system menu open | 3 | 83 | 133 | 133 | 12 | launcher 19ms, cursor 0ms |  |
| system menu idle | 0 | - | - | - | - |  | loop 63 fps, busy 2, draw 26, chrome 26 |
| app open: Calc | 1 | 51 | 51 | 51 | 19 | cursor 0ms |  |
| app idle: Calc | 0 | - | - | - | - |  | loop 62.5 fps, busy 2, draw 27, chrome 27 |
| app drag: Calc | 21 | 40 | 40 | 40 | 25 | calc 35ms, cursor 0ms | loop 49 fps, busy 9, draw 38, chrome 38 |
| app open: Settings | 1 | 50 | 50 | 50 | 20 | cursor 0ms |  |
| app idle: Settings | 0 | - | - | - | - |  | loop 62.5 fps, busy 3, draw 39, chrome 39 |
| app drag: Settings | 28 | 37 | 38 | 38 | 27 | settings 35ms, cursor 0ms | loop 47.5 fps, busy 11, draw 36, chrome 36 |
| app open: Files | 1 | 28 | 28 | 28 | 35 | cursor 1ms |  |
| app idle: Files | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 31, chrome 31 |
| app drag: Files | 28 | 25 | 25 | 25 | 40 | files 20ms, cursor 0ms | loop 54.5 fps, busy 7.5, draw 24, chrome 24 |
| app open: Appearance | 1 | 161 | 161 | 161 | 6 | cursor 0ms |  |
| app idle: Appearance | 0 | - | - | - | - |  | loop 63 fps, busy 3, draw 38, chrome 38 |
| app drag: Appearance | 28 | 118 | 228 | 229 | 8 | appearance 113ms, cursor 0ms | loop 18 fps, busy 44, draw 128, chrome 128 |
| app open: Storybook | 1 | 24 | 24 | 24 | 41 | cursor 0ms |  |
| app idle: Storybook | 0 | - | - | - | - |  | loop 62.5 fps, busy 3, draw 110, chrome 110 |
| app drag: Storybook | 26 | 21 | 21 | 22 | 47 | storybook 16ms, cursor 0ms | loop 56 fps, busy 8, draw 20, chrome 20 |
| app open: Get Carts | 3 | 488 | 2175 | 2175 | 2 | cursor 0ms |  |
| app idle: Get Carts | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 22, chrome 22 |
| app drag: Get Carts | 26 | 33 | 34 | 34 | 30 | getcarts 29ms, cursor 0ms | loop 51 fps, busy 9, draw 32, chrome 32 |
| app open: Paint | 1 | 37 | 37 | 37 | 27 | cursor 1ms |  |
| Paint idle | 0 | - | - | - | - |  | loop 62 fps, busy 2, draw 31, chrome 31 |
| Paint stroke | 41 | 30 | 30 | 30 | 33 | artwork 25ms, cursor 0ms | loop 46 fps, busy 13, draw 28, chrome 28 |
| editor open | 1 | 60 | 60 | 60 | 16 | cursor 0ms |  |
| editor tab switch: Config | 1 | 30 | 30 | 30 | 33 | cards 28ms, cursor 0ms |  |
| editor tab idle: Config | 0 | - | - | - | - |  | loop 60 fps, busy 5, draw 28, chrome 28 |
| editor tab switch: Blocks | 2 | 38 | 38 | 38 | 26 | cursor 0ms |  |
| editor tab idle: Blocks | 0 | - | - | - | - |  | loop 63 fps, busy 2, draw 27, chrome 27 |
| editor tab switch: Code | 2 | 249 | 249 | 249 | 4 | cursor 0ms |  |
| editor tab idle: Code | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 31, chrome 31 |
| editor tab switch: Sprites | 2 | 662 | 662 | 662 | 1 | cursor 0ms |  |
| editor tab idle: Sprites | 0 | - | - | - | - |  | loop 62 fps, busy 2, draw 48, chrome 48 |
| editor tab switch: Map | 2 | 613 | 613 | 613 | 1 | cursor 0ms |  |
| editor tab idle: Map | 0 | - | - | - | - |  | loop 62 fps, busy 2, draw 48, chrome 48 |
| editor tab switch: Scene | 2 | 55 | 55 | 55 | 18 | cursor 0ms |  |
| editor tab idle: Scene | 0 | - | - | - | - |  | loop 62 fps, busy 2, draw 47, chrome 47 |
| editor tab switch: Music | 2 | 36 | 36 | 36 | 27 | cursor 0ms |  |
| editor tab idle: Music | 0 | - | - | - | - |  | loop 62 fps, busy 2, draw 42, chrome 42 |
| Notes typing (1 key / 4 frames) | 133 | 22 | 23 | 24 | 45 | desktop 19ms, cursor 0ms | loop 35 fps, busy 28, draw 22, chrome 5 |
| Notes idle (editor open) | 98 | 23 | 24 | 745 | 43 | desktop 19ms, cursor 0ms | loop 35 fps, busy 28, draw 22, chrome 5.5 |

**Memory**

- after boot (desk): psram 8192K total, 5234K free (largest 5120K, low-water 5234K); sram 259K total, 87K free (largest 48K, low-water 81K); dma 251K total, 80K free (largest 48K, low-water 73K); gc heap holds 1024K, live 537K, 5 areas; python heap after collect: live 537K free 462K
- editor open: psram 8192K total, 3874K free (largest 3840K, low-water 3874K); sram 259K total, 33K free (largest 29K, low-water 13K); dma 251K total, 30K free (largest 29K, low-water 13K); gc heap holds 2047K, live 1181K, 6 areas; python heap after collect: live 1181K free 817K

**Carts** (`tools/p4_perf.py --board guition_s3`, WiFi off, median drawn fps over 4 windows of 2 s after a 4 s settle; diag column is the same run with `--diag`; phases are draw/flush/logic/render/chrome ms, `-` = no value for a Lua cart)

| cart | fps (diag off) | worst window | fps (diag on) | phase ms (diag on) |
|---|---|---|---|---|
| Brick Siege | 50.3 | 49.5 | 44.5 | 15/0/0/9/5 |
| Brick Siege Lua | 55.4 | 54.2 | 50.0 | 13/0/2/7/4 |
| Sakura | 30.0 | 29.8 | 30.0 | 13/0/3/7/3 |
| Sakura Lua | 30.0 | 29.8 | 30.0 | 13/0/3/7/3 |
| Hop Quest | 57.6 | 56.2 | 53.0 | 12/0/2/7/3 |
| Sky Run | 59.5 | 56.4 | 55.0 | 11/0/1/7/3 |
| Letter Blitz | 45.5 | 45.2 | 42.0 | 17/0/1/12/4 |
| Star Catcher | 62.8 | 61.8 | 58.0 | 10/0/1/6/4 |


### Guition P4 (`guition_p4`)

Image `784560e6`, build headroom 2061 KiB.

**Shell** (painted-frame ms from `tools/p4_bench.py`'s meter; fps@median = 1000/median; 0 painted frames = idle paints zero. PERF diag column = median of PERF samples under `diag 1` while the same gesture repeats for about 5.5 s; `None` = the board has no such field.)

| scenario | painted frames | median ms | p90 ms | max ms | fps@median | top layers (median ms) | PERF diag |
|---|---|---|---|---|---|---|---|
| home / desk idle | 0 | - | - | - | - |  | loop 62 fps, busy 1, draw 5, chrome 5, wmr/wmw/wms None/2/None, fence/gfence 0/0 |
| home: home drag-scroll (slow) | 41 | 41 | 53 | 167 | 24 | launcher 38ms, cursor 0ms | |
| home: fling: frames until idle | 0 | - | - | - | - |  | |
| home: idle after the fling | 0 | - | - | - | - |  | |
| home: five short flicks | 25 | 55 | 169 | 172 | 18 | launcher 51ms, cursor 0ms | |
| home: held-key glide (12 presses right) | 12 | 171 | 173 | 174 | 5 | launcher 168ms, cursor 0ms | |
| home: idle after the glide | 0 | - | - | - | - |  | |
| home: tab switch (x4) | 4 | 178 | 179 | 179 | 5 | launcher 175ms, cursor 0ms | |
| home: home idle, live wallpaper moybyte.ocean_desktop | 26 | 112 | 112 | 113 | 8 | launcher 108ms, cursor 0ms | |
| home: home drag, live wallpaper moybyte.ocean_desktop | 64 | 108 | 111 | 119 | 9 | launcher 104ms, cursor 0ms | |
| Library / console mode: library idle | 0 | - | - | - | - |  | |
| Library / console mode: library drag-scroll  [reference] | 46 | 44 | 58 | 172 | 22 | launcher 42ms, cursor 0ms | |
| Library / console mode: PLAY, three windows parked | 2 | 274 | 274 | 274 | 3 | launcher 271ms, windows 128ms, cursor 1ms | |
| Library / console mode: X, three windows back | 2 | 346 | 346 | 346 | 2 | launcher 215ms, windows 129ms, cursor 0ms | |
| Library / console mode: X, one stamp released | 2 | 348 | 348 | 348 | 2 | launcher 218ms, windows 128ms, cursor 0ms | |
| Library / console mode: library idle, live wallpaper moybyte.ocean_desktop (desk parked) | 26 | 110 | 111 | 113 | 9 | launcher 107ms, cursor 0ms | |
| system menu open | 3 | 264 | 265 | 265 | 3 | launcher 71ms, windows 2ms, cursor 1ms |  |
| system menu idle | 0 | - | - | - | - |  | loop 62 fps, busy 1, draw 41, chrome 41, wmr/wmw/wms 47/2/None, fence/gfence 0/0 |
| app open: Calc | 1 | 182 | 182 | 182 | 5 | launcher 133ms, windows 46ms, cursor 0ms |  |
| app idle: Calc | 0 | - | - | - | - |  | loop 62.5 fps, busy 3.5, draw 49, chrome 49, wmr/wmw/wms 49/43/7, fence/gfence 0/0 |
| app drag: Calc | 21 | 31 | 40 | 43 | 32 | windows 26ms, launcher 2ms, cursor 0ms | loop 47 fps, busy 11, draw 30, chrome 30, wmr/wmw/wms None/33/7, fence/gfence 2.4/0.2 |
| window drag: Calc | 61 | 22 | 24 | 102 | 45 | windows 11ms, launcher 9ms, cursor 0ms | loop 45 fps, busy 15, draw 22, chrome 22, wmr/wmw/wms 7/11/7, fence/gfence 3.8/0.5 |
| app open: Settings | 1 | 177 | 177 | 177 | 5 | launcher 123ms, windows 52ms, cursor 0ms |  |
| app idle: Settings | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 44, chrome 44, wmr/wmw/wms 53/51/10, fence/gfence 0/0 |
| app drag: Settings | 28 | 35 | 46 | 51 | 28 | windows 30ms, launcher 2ms, cursor 0ms | loop 40 fps, busy 16, draw 36, chrome 36, wmr/wmw/wms None/40/10, fence/gfence 3/0.2 |
| window drag: Settings | 61 | 24 | 26 | 115 | 41 | windows 12ms, launcher 9ms, cursor 0ms | loop 42 fps, busy 17, draw 29, chrome 29, wmr/wmw/wms 6/12/10, fence/gfence 4.7/0.6 |
| app open: Files | 2 | 285 | 285 | 285 | 3 | windows 148ms, launcher 133ms, cursor 1ms |  |
| app idle: Files | 0 | - | - | - | - |  | loop 62 fps, busy 4, draw 49, chrome 49, wmr/wmw/wms 54/71/13, fence/gfence 0/0 |
| app drag: Files | 28 | 56 | 71 | 127 | 17 | windows 52ms, launcher 2ms, cursor 0ms | loop 32 fps, busy 23, draw 68, chrome 68, wmr/wmw/wms None/64/13, fence/gfence 2.4/0.3 |
| window drag: Files | 61 | 26 | 27 | 143 | 38 | windows 13ms, launcher 10ms, cursor 0ms | loop 39 fps, busy 20, draw 41, chrome 41, wmr/wmw/wms 49/78/12, fence/gfence 14.6/0.6 |
| app open: Appearance | 1 | 311 | 311 | 311 | 3 | windows 175ms, launcher 134ms, cursor 0ms |  |
| app idle: Appearance | 0 | - | - | - | - |  | loop 63 fps, busy 3, draw 69, chrome 69, wmr/wmw/wms 49/173/35, fence/gfence 0/0 |
| app drag: Appearance | 28 | 141 | 177 | 228 | 7 | windows 135ms, launcher 4ms, cursor 0ms | loop 19 fps, busy 85, draw 146.5, chrome 146.5, wmr/wmw/wms None/134.5/35, fence/gfence 1.5/0.2 |
| window drag: Appearance | 61 | 78 | 82 | 240 | 12 | launcher 22ms, windows 15ms, cursor 0ms | loop 12 fps, busy 84, draw 83, chrome 83, wmr/wmw/wms 17/54/35, fence/gfence 2.7/0.3 |
| app open: Storybook | 1 | 217 | 217 | 217 | 4 | launcher 135ms, windows 80ms, cursor 0ms |  |
| app idle: Storybook | 0 | - | - | - | - |  | loop 61 fps, busy 3, draw 108, chrome 108, wmr/wmw/wms 49/78/35, fence/gfence 0/0 |
| app drag: Storybook | 26 | 31 | 32 | 84 | 32 | windows 25ms, launcher 3ms, cursor 0ms | loop 47.5 fps, busy 11, draw 34, chrome 34, wmr/wmw/wms None/24/36, fence/gfence 1.8/0.2 |
| window drag: Storybook | 61 | 78 | 81 | 146 | 12 | launcher 23ms, windows 15ms, cursor 0ms | loop 12 fps, busy 85, draw 67, chrome 67, wmr/wmw/wms 16/55/34, fence/gfence 2.8/0.3 |
| app open: Get Carts | 1 | 8360 | 8360 | 8360 | 0 | windows 8138ms, launcher 218ms, cursor 1ms |  |
| app idle: Get Carts | 0 | - | - | - | - |  | loop 63 fps, busy 2, draw 75, chrome 75, wmr/wmw/wms 48/41/11, fence/gfence 0/0 |
| app drag: Get Carts | 26 | 22 | 23 | 39 | 45 | windows 17ms, launcher 2ms, cursor 0ms | loop 55 fps, busy 8, draw 23, chrome 23, wmr/wmw/wms None/17/11, fence/gfence 2.5/0.3 |
| window drag: Get Carts | 61 | 24 | 25 | 106 | 41 | windows 12ms, launcher 9ms, cursor 0ms | loop 41 fps, busy 18, draw 28.5, chrome 28.5, wmr/wmw/wms 31/28.5/10.5, fence/gfence 4.6/0.5 |
| app open: Paint | 1 | 236 | 236 | 236 | 4 | launcher 126ms, windows 108ms, cursor 0ms |  |
| Paint idle | 0 | - | - | - | - |  | loop 62.5 fps, busy 3.5, draw 54, chrome 54, wmr/wmw/wms 53/108/36, fence/gfence 0/0 |
| Paint stroke | 41 | 70 | 72 | 113 | 14 | windows 64ms, launcher 3ms, cursor 0ms | loop 28 fps, busy 27, draw 68, chrome 68, wmr/wmw/wms None/64/36, fence/gfence 2.4/0.3 |
| window drag: PROJECTS | 61 | 78 | 82 | 185 | 12 | launcher 23ms, windows 15ms, cursor 0ms | loop 19 fps, busy 58, draw 77.5, chrome 77.5, wmr/wmw/wms 17/56/34, fence/gfence 2.7/0.3 |
| default desk run: projects window open+settle | 0 | - | - | - | - |  | |
| default desk run: projects window drag-scroll | 31 | 66 | 88 | 188 | 15 | windows 60ms, launcher 4ms, cursor 0ms | |
| default desk run: projects window tap card (opens Editor) | 2 | 120 | 120 | 120 | 8 | windows 113ms, launcher 4ms, cursor 0ms | |
| default desk run: settings idle | 0 | - | - | - | - |  | |
| default desk run: settings scroll drag | 28 | 36 | 65 | 177 | 27 | windows 31ms, launcher 2ms, cursor 0ms | |
| default desk run: settings tap row | 4 | 47 | 47 | 47 | 21 | windows 41ms, launcher 3ms, cursor 1ms | |
| default desk run: window drag (settings) | 61 | 79 | 80 | 171 | 12 | windows 66ms, launcher 10ms, cursor 0ms | |
| editor open | 1 | 227 | 227 | 227 | 4 | launcher 132ms, windows 92ms, cursor 0ms |  |
| editor tab switch: Config | 1 | 148 | 148 | 148 | 6 | windows 89ms, launcher 56ms, cursor 0ms |  |
| editor tab idle: Config | 0 | - | - | - | - |  | loop 62 fps, busy 5, draw 96, chrome 96, wmr/wmw/wms 51/90/35, fence/gfence 0/0 |
| editor tab switch: Blocks | 2 | 159 | 159 | 159 | 6 | windows 152ms, launcher 4ms, cursor 1ms |  |
| editor tab idle: Blocks | 0 | - | - | - | - |  | loop 58 fps, busy 5, draw 101, chrome 101, wmr/wmw/wms None/122/35, fence/gfence 0/0 |
| editor tab switch: Code | 2 | 148 | 148 | 148 | 6 | windows 142ms, launcher 4ms, cursor 0ms |  |
| editor tab idle: Code | 0 | - | - | - | - |  | loop 62 fps, busy 3.5, draw 104, chrome 104, wmr/wmw/wms None/120/36, fence/gfence 0/0 |
| editor tab switch: Sprites | 2 | 544 | 544 | 544 | 1 | windows 535ms, launcher 7ms, cursor 0ms |  |
| editor tab idle: Sprites | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 114, chrome 114, wmr/wmw/wms None/168/35, fence/gfence 0/0 |
| editor tab switch: Map | 1 | 6797 | 6797 | 6797 | 0 | windows 6790ms, launcher 3ms, cursor 0ms |  |
| editor tab idle: Map | 0 | - | - | - | - |  | loop 63 fps, busy 3, draw 119, chrome 119, wmr/wmw/wms None/145/36, fence/gfence 0/0 |
| editor tab switch: Scene | 2 | 137 | 137 | 137 | 7 | windows 131ms, launcher 5ms, cursor 0ms |  |
| editor tab idle: Scene | 0 | - | - | - | - |  | loop 62.5 fps, busy 3, draw 118, chrome 118, wmr/wmw/wms None/109/35, fence/gfence 0/0 |
| editor tab switch: Music | 2 | 94 | 94 | 94 | 10 | windows 88ms, launcher 4ms, cursor 0ms |  |
| editor tab idle: Music | 0 | - | - | - | - |  | loop 62 fps, busy 3, draw 112, chrome 112, wmr/wmw/wms None/73/36, fence/gfence 0/0 |
| window drag: Editor | 61 | 80 | 84 | 156 | 12 | launcher 23ms, windows 17ms, cursor 0ms | loop 11 fps, busy 88, draw 75, chrome 75, wmr/wmw/wms 15/59/35, fence/gfence 2.7/0.3 |
| Notes typing (1 key / 4 frames) | 182 | 15 | 16 | 17 | 66 |  | loop 47 fps, busy 21, draw 14, chrome 4, wmr/wmw/wms None/38/None, fence/gfence 10.1/192.8 |
| Notes idle (editor open) | 111 | 15 | 16 | 806 | 66 |  | loop 49 fps, busy 20, draw 14, chrome 4, wmr/wmw/wms None/38/None, fence/gfence 10.4/201.6 |

**Memory**

- after boot (desk): psram 32768K total, 14421K free (largest 14336K, low-water 14421K); sram 440K total, 185K free (largest 96K, low-water 184K); dma 403K total, 150K free (largest 96K, low-water 148K); gc heap holds 1023K, live 641K, 5 areas; python heap after collect: live 641K free 358K
- editor open: psram 32768K total, 5131K free (largest 3648K, low-water 5131K); sram 440K total, 168K free (largest 80K, low-water 165K); dma 403K total, 132K free (largest 80K, low-water 129K); gc heap holds 8184K, live 2342K, 8 areas; python heap after collect: live 2342K free 5653K

**Carts** (`tools/p4_perf.py --board guition_p4`, WiFi off, median drawn fps over 4 windows of 2 s after a 4 s settle; diag column is the same run with `--diag`; phases are draw/flush/logic/render/chrome ms, `-` = no value for a Lua cart)

| cart | fps (diag off) | worst window | fps (diag on) | phase ms (diag on) |
|---|---|---|---|---|
| Brick Siege | 62.5 | 62.5 | 62.5 | 7/1/0/4/2 |
| Brick Siege Lua | 62.5 | 62.5 | 62.5 | 8/1/2/3/3 |
| Sakura | 29.9 | 29.9 | 30.0 | 12/1/3/5/3 |
| Sakura Lua | 29.9 | 29.9 | 30.0 | 12/1/3/5/3 |
| Hop Quest | 57.3 | 57.3 | 55.0 | 11/1/1/7/3 |
| Sky Run | 58.5 | 58.4 | 56.0 | 11/1/0/7/3 |
| Letter Blitz | 48.9 | 48.8 | 47.0 | 14/1/1/10/3 |
| Star Catcher | 62.5 | 62.5 | 63.0 | 6/1/1/3/2 |

The cart ledger, the T-Deck and the Waveshare P4 are on #66 and #58, with the list of odd readings.

### nikola-j — 2026-10-22

## After the 2026-10 app/editor restyle: the phase gate's perf pass (dev dc01101c), beside the baseline (784560e6)

The same measurements as the baseline comment, on today's dev, row by row. Each board was flashed once with `tools/board.py BOARD flash` from a worktree at dev `dc01101c` (the gate's board pass had already run; no suite was run for this). One run per number, no repeats, WiFi off on every board (`state` wifi down, no holder), boards measured one at a time, each rebooted and settled 20 s before its shell run. Themes as the gate's pass left them (T-Deck `custom` dark, Guition S3 `moy` light, Waveshare P4 `blocks` light, Guition P4 `custom` light); the baseline did not record its theme. Nothing was changed for the measurement.

The run is a tool now: `tools/shell_bench.py --board B --out DIR --gate` (the baseline's scratch driver and chain, plus the phase gate's new scenarios), and these tables are its `--report --against` the baseline's raw files.

How to read: as the baseline's ("How to read the tables" there), with each cell `before → after` (one value where they agree, one value alone on a new row) and:
- **Δ median**: after − before, ms; `new` = no baseline row.
- **flag**: median up more than 10% and 2 ms; `N→M frames at 60 Hz` where the median crossed a 16.7 ms boundary; `paints at idle` where an idle row that painted 0 now paints; `loop -N%` where PERF's looped rate fell more than 10%.
- **PERF diag** adds `gc n/total max`: the collector's stops summed over the ~5.5 s window (PERF's `gc=` field, new since the baseline).
- New rows: the Editor's Code scroll, the sprite pickers' open, the desk Editor's five workspaces and its docked playtest, My Art, the system menu's move, Paint's window drag and 27 s of strokes for the collector, the `tests/fixtures/ui_page` carts idle and with an arrow held, the pause menu over Star Catcher and the frames after Resume, memory after the home's carousel, and `p4_bench.py` `--painter`, `--repaint` (each app and `editor:code`), `--popovers` and (desk) `--desk-scale`.

Deviations from one clean chain: the T-Deck's `--home` and the memory after it were re-taken after a reboot (the first pass ran over a cart the shell run had left up); the Guition S3's shell run was re-taken after a reboot, after its other steps (a tool error stopped the first); `--painter` answered nothing on every board's first run (its snippet no longer found `ui_draw`; fixed in the tool) and was re-run on the T-Deck alone after its roster, on the others in order.

### Regressions, ranked by cost (measured, not fixed here)

1. **Notes on the Guition P4 is a collector storm.** With Notes merely open (fresh boot, no typing) PERF reads `fps=0/5`, busy ~190 ms, and `gc=11/980ms/89ms` every 2 s sample: about half of every second is spent collecting; in the shell run, typing and idle both read loop 3 fps, 0 painted frames, `gc 12/3000ms max 250ms` in 5.5 s. The Waveshare P4 paints but at 14 → 58 ms a frame (loop 50 → 13 fps), the window-stack pass `wmw` 31 → 92 ms; Guition S3 +7 ms (+30%, loop 35 → 29), T-Deck +3/+4 ms (+14-17%, loop 40 → 33). The surface is Notes on the public UI API (`f7c42799`).
2. **The desk Editor (step 30) costs 2-4× on the P4s.** Window drag of the Editor 27 → 125 ms (Waveshare, loop 28 → 12) and 80 → 163 ms (Guition P4), `wmw` 37 → 121 / 59 → 157: the window's content is re-stamped every drag frame. Tab switches +60 to +174 ms (Waveshare Blocks 125 → 284, Music 67 → 168; Guition P4 Blocks 159 → 333, Sprites 544 → 740, Music 94 → 212); a workspace switch is 129-187 ms (Waveshare) and 208-255 ms (Guition P4); a Code scroll paints 137 / 175 ms a frame at 17 / 5 loop fps; `--repaint editor:code` 165 ms (Waveshare).
3. **Guition P4 PSRAM with the Editor open: 5131K → 1080K free** (largest block 880K, low-water 1080K); the python heap holds 8184K in both runs, live 2342K → 2677K, so ~4 MB more is held outside it. The `--repaint editor:code` step then could not open the Editor (a device error, no frames). The Waveshare P4's python heap with the Editor open grows 4092K → 8183K (PSRAM free 19032K → 12539K), and after the home's carousel it holds 16365K (PSRAM free 5130K, largest 2944K).
4. **The menu popover over a running playtest repaints the desk under it every playtest frame** (`--popovers`, no baseline row): 306 ms a frame on the Waveshare P4 (sysmenu 117, launcher 94, windows 93 ms), 1161 ms on the Guition P4 (launcher 874 ms), for as long as the menu is open, idle included. The clock and battery popovers are 12-25 ms.
5. **Get Carts' drag**: Waveshare 17 → 51 ms (+200%, loop 57 → 33, `wmw` 14 → 47), Guition P4 22 → 55 (+150%), T-Deck 18 → 25 (+39%, loop -10%); its window drag Waveshare 18 → 26, Guition P4 24 → 54 (+125%). Get Carts opens at its designed (larger) desk size since `3e047d98`; its open frame on the Guition P4 is 8.4 → 10.3 s.
6. **Storybook's drag**: Waveshare 14 → 30 ms (+114%, loop 59 → 47.5, draw 18 → 35), Guition P4 31 → 38, T-Deck 10 → 14 (+40%); its open +3 to +12 ms everywhere.
7. **Image headroom down 356-392 KiB on every board**: T-Deck 942 → 586, Guition S3 979 → 623, Waveshare P4 2598 → 2207, Guition P4 2061 → 1669 KiB (all above their floors). 55 KB of it is the outline faces' table (`native/moy_gfx/moy_path_faces.h`); the rest is not split here (runtime/ is +10.8k net lines since the baseline: Paint, Storybook's stories, the desk Editor, Get Carts).
8. **T-Deck memory**: the python heap holds 2046K right after boot (was 1023K, 6 areas against 5; live 628K → 660K), PSRAM free 6002K → 4975K; with the Editor open PSRAM free 4870K → 3112K and the internal-SRAM low-water 60K → 25K, DMA-capable 53K → 17K.
9. **Paint's open** +19 to +25 ms on every board (T-Deck 28 → 48, Guition S3 37 → 56, Waveshare 162 → 187).
10. **Handheld Editor tabs**: T-Deck Map 130 → 203, Music 31 → 59, Blocks 33 → 44, Config 18 → 25, open 44 → 59; Guition S3 Sprites 662 → 808, Music 36 → 62, Blocks 38 → 49.
11. **Appearance's drag under PERF**: loop 24 → 6 (Waveshare) and 19 → 6 (Guition P4), busy 31 → 154 / 85 → 169, with 8 collections (558 ms) in the Waveshare window; its Bench median moved +12 / +13 ms. Its open +19 to +30 ms (Guition S3 161 → 191).
12. **Guition P4 window drags** +15-30 ms in the default run (settings 79 → 94, files 108 → 128); PROJECTS loop 19 → 12.
13. Smaller: edit thrash +14 to +30 ms; Letter Blitz on the T-Deck 55.4 → 53.3 fps (the only roster row that moved more than a fps; every other cart within ±1).

### New rows worth reading
- **Paint's collector**: one stop of 287 ms in 29 s of strokes on the T-Deck, 247 ms in 28 s on the Guition S3. On the P4s the 5.5 s stroke row carries one stop each, 156 ms (Waveshare) and 168 ms (Guition P4); the 27 s run, taken later with the Editor's 8 MB heap, saw none on the Waveshare and one of 325 ms on the Guition P4. How often it comes follows the heap's size at the time.
- **The `ui_page` fixture paints every frame at idle**, Python and Lua alike (172-189 frames in 3 s, 11-19 ms each, loop 41-58), where step 11a's perf expects a settled page to paint zero. A held arrow is the same cost.
- **Pause menu**: open 47 / 91 / 165 / 289 ms and each row moved 45 / 88 / 166 / 274 ms (T-Deck / Guition S3 / Waveshare / Guition P4); Resume's first frames are 15 / 9 ms on the S3s and 118 / 161 ms on the P4s (the launcher layer redraws, 86 / 143 ms). System menu move: 45 / 78 / 155 / 253 ms a row.
- **Better than the baseline**: Paint stroke 23 → 12 (T-Deck), 49 → 9 (Waveshare), 70 → 15 ms (Guition P4); Appearance drag loop 14 → 37 fps (T-Deck); T-Deck Sprites tab 568 → 480; "switch to a seed" 238 → 84 (T-Deck); the home's fling now paints its frames on the Guition S3 and both P4s (it painted zero in the baseline).
- The Guition P4's `--desk-scale` ran both passes at 1x (the 2x package did not take); its rows are named so.

### Guition S3 (`guition_s3`)

Image `dc01101c`, build headroom 623 KiB (was 979, -356).

**Shell**

| scenario | frames | median ms | Δ median | p90 ms | max ms | top layers (median ms) | PERF diag | flag |
|---|---|---|---|---|---|---|---|---|
| home/desk idle | 0 | - |  | - | - |  | loop 62, busy 4, draw 16, gc 0/0ms max 0ms |  |
| system menu open | 3 | 83 → 84 | +1 | 133 → 134 | 133 → 134 | launcher 19ms, cursor 0ms |  | 5→6 frames at 60 Hz |
| system menu idle | 0 | - |  | - | - |  | loop 63 → 62, busy 2, draw 26 → 25, gc 0/0ms max 0ms |  |
| app open: Calc | 1 | 51 | +0 | 51 | 51 | cursor 0ms |  |  |
| app idle: Calc | 0 | - |  | - | - |  | loop 62.5, busy 2 → 3, draw 27, gc 0/0ms max 0ms |  |
| app drag: Calc | 21 | 40 → 39 | -1 | 40 | 40 | calc 34ms, cursor 0ms | loop 49, busy 9, draw 38, gc 1/109ms max 109ms |  |
| app open: Settings | 1 | 50 | +0 | 50 | 50 | cursor 0ms |  |  |
| app idle: Settings | 0 | - |  | - | - |  | loop 62.5 → 62, busy 3, draw 39 → 37, gc 0/0ms max 0ms |  |
| app drag: Settings | 28 | 37 → 38 | +1 | 38 | 38 → 39 | settings 36ms, cursor 0ms | loop 47.5 → 47, busy 11, draw 36, gc 0/0ms max 0ms |  |
| app open: Files | 1 | 28 → 29 | +1 | 28 → 29 | 28 → 29 | cursor 0ms |  |  |
| app idle: Files | 0 | - |  | - | - |  | loop 62 → 63, busy 3, draw 31 → 32, gc 0/0ms max 0ms |  |
| app drag: Files | 28 | 25 → 26 | +1 | 25 → 26 | 25 → 26 | files 21ms, cursor 0ms | loop 54.5 → 54, busy 7.5 → 8, draw 24 → 25, gc 1/114ms max 114ms |  |
| app open: Appearance | 1 | 161 → 191 | +30 | 161 → 191 | 161 → 191 | cursor 0ms |  | +19%; 10→12 frames at 60 Hz |
| app idle: Appearance | 0 | - |  | - | - |  | loop 63, busy 3, draw 38 → 59, gc 0/0ms max 0ms |  |
| app drag: Appearance | 28 | 118 → 145 | +27 | 228 → 261 | 229 → 262 | appearance 139ms, cursor 0ms | loop 18 → 19, busy 44 → 43, draw 128 → 157, gc 4/459ms max 115ms | +23%; 8→9 frames at 60 Hz |
| app open: Storybook | 1 | 24 → 27 | +3 | 24 → 27 | 24 → 27 | cursor 0ms |  | +12% |
| app idle: Storybook | 0 | - |  | - | - |  | loop 62.5 → 63, busy 3, draw 110 → 144, gc 0/0ms max 0ms |  |
| app drag: Storybook | 26 → 28 | 21 | +0 | 21 | 22 → 21 | storybook 16ms, cursor 0ms | loop 56, busy 8, draw 20, gc 0/0ms max 0ms |  |
| app open: Get Carts | 3 → 4 | 488 → 774 | +286 | 2175 → 1704 | 2175 → 1704 | cursor 0ms |  | +59%; 30→47 frames at 60 Hz |
| app idle: Get Carts | 0 | - |  | - | - |  | loop 62 → 63, busy 3, draw 22 → 21, gc 0/0ms max 0ms |  |
| app drag: Get Carts | 26 → 28 | 33 → 30 | -3 | 34 → 30 | 34 → 30 | getcarts 25ms, cursor 0ms | loop 51 → 47, busy 9 → 12, draw 32 → 29, gc 0/0ms max 0ms |  |
| app open: Paint | 1 | 37 → 56 | +19 | 37 → 56 | 37 → 56 | cursor 0ms |  | +51%; 3→4 frames at 60 Hz |
| Paint idle | 0 | - |  | - | - |  | loop 62, busy 2 → 3, draw 31 → 29, gc 0/0ms max 0ms |  |
| Paint stroke | 41 | 30 → 12 | -18 | 30 → 13 | 30 → 47 | artwork 3ms, cursor 0ms | loop 46 → 60.5, busy 13 → 6.5, draw 28 → 11, gc 0/0ms max 0ms |  |
| Notes typing (1 key / 4 frames) | 133 → 113 | 22 → 29 | +7 | 23 → 29 | 24 → 30 | desktop 27ms, cursor 0ms | loop 35 → 29, busy 28 → 34, draw 22 → 29, gc 1/178ms max 178ms | +32%; loop -17% |
| Notes idle (editor open) | 98 → 91 | 23 → 30 | +7 | 24 → 31 | 745 → 31 | desktop 28ms, cursor 0ms | loop 35 → 29, busy 28 → 34, draw 22 → 30, gc 0/0ms max 0ms | +30%; loop -17% |
| editor open | 1 | 60 → 59 | -1 | 60 → 59 | 60 → 59 | cursor 1ms |  |  |
| editor tab switch: Config | 1 | 30 → 28 | -2 | 30 → 28 | 30 → 28 | cards 26ms, cursor 0ms |  |  |
| editor tab idle: Config | 0 | - |  | - | - |  | loop 60 → 63, busy 5 → 3, draw 28 → 30, gc 0/0ms max 0ms |  |
| editor tab switch: Blocks | 2 | 38 → 49 | +11 | 38 → 49 | 38 → 49 | cursor 0ms |  | +29% |
| editor tab idle: Blocks | 0 | - |  | - | - |  | loop 63, busy 2 → 3, draw 27 → 29, gc 0/0ms max 0ms |  |
| editor tab switch: Code | 2 | 249 → 74 | -175 | 249 → 74 | 249 → 74 | cursor 0ms |  |  |
| editor tab idle: Code | 0 | - |  | - | - |  | loop 62, busy 3, draw 31 → 32, gc 0/0ms max 0ms |  |
| editor tab switch: Sprites | 2 | 662 → 808 | +146 | 662 → 808 | 662 → 808 | cursor 0ms |  | +22%; 40→49 frames at 60 Hz |
| editor tab idle: Sprites | 0 | - |  | - | - |  | loop 62 → 63, busy 2 → 3, draw 48 → 50, gc 0/0ms max 0ms |  |
| editor tab switch: Map | 2 | 613 → 539 | -74 | 613 → 539 | 613 → 539 | cursor 0ms |  |  |
| editor tab idle: Map | 0 | - |  | - | - |  | loop 62, busy 2 → 3, draw 48 → 50, gc 0/0ms max 0ms |  |
| editor tab switch: Scene | 2 | 55 → 56 | +1 | 55 → 56 | 55 → 56 | cursor 0ms |  |  |
| editor tab idle: Scene | 0 | - |  | - | - |  | loop 62 → 63, busy 2 → 3, draw 47 → 50, gc 0/0ms max 0ms |  |
| editor tab switch: Music | 2 | 36 → 62 | +26 | 36 → 62 | 36 → 62 | cursor 0ms |  | +72%; 3→4 frames at 60 Hz |
| editor tab idle: Music | 0 | - |  | - | - |  | loop 62 → 62.5, busy 2 → 3, draw 42 → 50, gc 0/0ms max 0ms |  |
| editor Code scroll | 26 | 47 | new | 53 | 55 | code 46ms, cursor 0ms | loop 38, busy 17, draw 47, gc 1/190ms max 190ms |  |
| editor sprite pickers open | 3 | 262 | new | 443 | 443 | paint 259ms, cursor 0ms |  |  |
| editor sprite pickers idle | 0 | - | new | - | - |  | loop 62, busy 3, draw 77, gc 0/0ms max 0ms |  |
| app open: My Art | 1 | 140 | new | 140 | 140 | cursor 0ms |  |  |
| app idle: My Art | 0 | - | new | - | - |  | loop 62, busy 3, draw 70, gc 0/0ms max 0ms |  |
| app drag: My Art | 28 | 30 | new | 30 | 31 | myart 25ms, cursor 0ms | loop 47, busy 12, draw 29, gc 0/0ms max 0ms |  |
| system menu move (6 rows) | 7 | 78 | new | 296 | 296 | sysmenu 62ms, launcher 15ms, cursor 0ms | loop 58, busy 6, draw 68, gc 0/0ms max 0ms |  |
| Paint strokes, 27 s (the collector's stops) | 849 | 13 | new | 38 | 403 | artwork 3ms, cursor 0ms a collection every 27.8 s | loop 40, busy 21, draw 36, gc 1/247ms max 247ms |  |
| ui page idle: UI Page Py | 125 | 19 | new | 19 | 22 | desktop 15ms, cursor 0ms | loop 41, busy 24, draw 18, gc 1/260ms max 260ms |  |
| ui page held arrow: UI Page Py | 159 | 18 | new | 19 | 19 | desktop 15ms, cursor 0ms | loop 41, busy 24, draw 18, gc 0/0ms max 0ms |  |
| ui page idle: UI Page Lua | 137 | 17 | new | 18 | 18 | desktop 14ms, cursor 0ms | loop 43, busy 23, draw 17, gc 0/0ms max 0ms |  |
| ui page held arrow: UI Page Lua | 166 | 17 | new | 18 | 18 | desktop 14ms, cursor 0ms | loop 43, busy 23, draw 17, gc 0/0ms max 0ms |  |
| pause menu open (over Star Catcher) | 4 | 91 | new | 91 | 91 | desktop 0ms, cursor 0ms |  |  |
| pause menu idle | 0 | - | new | - | - |  | loop 63, busy 2, draw 27, gc 0/0ms max 0ms |  |
| pause menu move (6 rows) | 6 | 88 | new | 88 | 88 | pause 71ms, desktop 0ms, cursor 0ms | loop 57, busy 6, draw 74, gc 0/0ms max 0ms |  |
| Resume: the cart's frames after it | 101 | 11 | new | 11 | 16 | desktop 8ms, cursor 0ms first frames [9, 16, 11] ms |  |  |
| home: home idle | 0 | - |  | - | - |  |  |  |
| home: home drag-scroll (slow) | 41 → 53 | 40 → 45 | +5 | 41 → 48 | 80 → 160 | launcher 43ms, cursor 0ms |  | +12% |
| home: fling: frames until idle | 0 → 8 | - → 45 | was 0 frames | - → 81 | - → 81 | launcher 43ms, cursor 0ms |  | paints at idle (8 frames) |
| home: idle after the fling | 0 | - |  | - | - |  |  |  |
| home: five short flicks | 100 → 113 | 47 → 46 | -1 | 49 → 48 | 239 → 170 | launcher 44ms, cursor 0ms |  |  |
| home: held-key glide (12 presses right) | 30 → 44 | 45 → 47 | +2 | 82 → 84 | 85 → 167 | launcher 45ms, cursor 0ms |  |  |
| home: idle after the glide | 0 | - |  | - | - |  |  |  |
| home: tab switch (x4) | 4 | 77 | +0 | 77 → 81 | 77 → 81 | launcher 75ms, cursor 0ms |  |  |
| home: home idle, live wallpaper moybyte.ocean_desktop | 51 → 47 | 54 → 57 | +3 | 55 → 57 | 55 → 179 | launcher 55ms, cursor 0ms |  |  |
| home: home drag, live wallpaper moybyte.ocean_desktop | 80 | 57 | +0 | 60 → 59 | 69 → 186 | launcher 55ms, cursor 0ms |  |  |
| default run: edit thrash (held, 8 changes) | 9 | 360 → 359 | -1 | 571 → 505 | 571 → 505 | appearance 275ms, cursor 0ms |  |  |
| default run: switch from store | 1 | 104 → 96 | -8 | 104 → 96 | 104 → 96 | launcher 94ms, cursor 0ms |  |  |
| default run: switch to a seed | 1 | 102 → 100 | -2 | 102 → 100 | 102 → 100 | launcher 99ms, cursor 0ms |  |  |
| default run: cold switch from store | 1 | 91 → 87 | -4 | 91 → 87 | 91 → 87 | launcher 85ms, cursor 1ms |  |  |
| default run: cold switch to a seed | 1 | 102 → 101 | -1 | 102 → 101 | 102 → 101 | launcher 99ms, cursor 0ms |  |  |
| default run: window drag (settings) | 0 | - |  | - | - |  |  |  |
| default run: library drag-scroll  [reference] | 44 | 46 | +0 | 49 → 48 | 86 → 85 | launcher 44ms, cursor 0ms |  |  |
| default run: PLAY, three windows parked | 2 | 28 | +0 | 28 | 28 | files 18ms, launcher 16ms, cursor 0ms |  |  |
| default run: X, three windows back | 2 | 83 → 82 | -1 | 83 → 82 | 83 → 82 | launcher 80ms, cursor 0ms |  |  |
| default run: X, one stamp released | 2 | 82 | +0 | 82 | 82 | launcher 79ms, cursor 0ms |  |  |
| default run: library idle, live wallpaper moybyte.ocean_desktop (desk parked) | 46 → 47 | 61 → 60 | -1 | 61 | 62 → 61 | launcher 58ms, cursor 0ms |  |  |
| repaint run: repaint: settings | 146 | 37 | new | 38 | 44 | settings 35ms, cursor 0ms |  |  |
| repaint run: repaint: files | 197 | 26 | new | 26 | 177 | files 21ms, cursor 0ms |  |  |
| repaint run: repaint: calc | 140 | 39 | new | 40 | 43 | calc 34ms, cursor 0ms |  |  |
| repaint run: repaint: appearance | 38 | 145 | new | 147 | 297 | appearance 139ms, cursor 0ms |  |  |
| repaint run: repaint: storybook | 240 | 21 | new | 21 | 22 | storybook 16ms, cursor 0ms |  |  |
| repaint run: repaint: getcarts | 173 | 30 | new | 30 | 188 | getcarts 25ms, cursor 0ms |  |  |
| repaint run: repaint: artwork | 351 | 13 | new | 14 | 37 | artwork 1ms, cursor 0ms |  |  |
| repaint run: repaint: myart | 194 | 27 | new | 28 | 30 | myart 22ms, cursor 0ms |  |  |
| repaint run: repaint: editor:code | 100 | 54 | new | 55 | 233 | code 52ms, cursor 0ms |  |  |
| popovers: desk idle, three windows | 0 | - | new | - | - |  |  |  |
| popovers: popover open: menu, over windows | 3 | 85 | new | 89 | 89 | files 21ms, cursor 0ms |  |  |
| popovers: popover navigate x4: menu, over windows | 4 | 81 | new | 82 | 82 | sysmenu 59ms, files 17ms, cursor 0ms |  |  |
| popovers: popover idle: menu, over windows | 0 | - | new | - | - |  |  |  |
| popovers: popover close: menu, over windows | 2 | 30 | new | 30 | 30 | files 21ms, cursor 0ms |  |  |
| popovers: popover open: clock, over windows | 2 | 34 | new | 34 | 34 | cursor 0ms |  |  |
| popovers: popover open: battery, over windows | 2 | 41 | new | 41 | 41 | settings 39ms, cursor 1ms |  |  |
| popovers: window drag (files)  [reference] | 0 | - | new | - | - |  |  |  |
| popovers: playtest alone  [reference] | 188 | 11 | new | 12 | 16 | desktop 8ms, cursor 0ms |  |  |
| popovers: popover open: menu, over playtest | 115 | 10 | new | 11 | 11 | desktop 7ms, cursor 0ms |  |  |
| popovers: popover open: clock, over playtest | 116 | 10 | new | 11 | 12 | desktop 8ms, cursor 0ms |  |  |
| popovers: popover open: battery, over playtest | 115 | 10 | new | 11 | 11 | desktop 7ms, cursor 0ms |  |  |
| popovers: dirty frame, same minute | 68 | 10 | new | 11 | 11 | desktop 7ms, cursor 0ms |  |  |
| popovers: minute boundary frame | 69 | 10 | new | 11 | 11 | desktop 7ms, cursor 0ms |  |  |

**Memory**

- after boot (desk): psram free 5234K → 5230K (-4K), largest 5120K, low-water 5230K; sram free 87K (+0K), largest 48K, low-water 80K; dma free 80K (+0K), largest 48K, low-water 73K; gc heap holds 1024K, live 537K → 589K, 5 areas; python heap after collect: live 537K → 589K free 462K → 410K
- editor open: psram free 3874K → 3978K (+104K), largest 3904K, low-water 3912K; sram free 33K → 35K (+2K), largest 31K, low-water 16K; dma free 30K → 33K (+3K), largest 31K, low-water 15K; gc heap holds 2047K, live 1181K → 1259K, 6 areas; python heap after collect: live 1181K → 1259K free 817K → 739K
- after the home's carousel: psram free - → 3918K, largest 3840K, low-water 3918K; sram free - → 87K, largest 48K, low-water 71K; dma free - → 80K, largest 48K, low-water 64K; gc heap holds - → 2047K, live - → 594K, - → 6 areas; python heap after collect: live - → 594K free - → 1405K

**--painter** (us a call)

| part | surface us/call | sprite us/call |
|---|---|---|
| button 96x32 (9-slice) | 121 | 349 |
| window frame 230x110 (9-slice + 3 title buttons) | 825 | 829 |

| shape (Moy Day) | us/call |
|---|---|
| cast card 96x96 | 2671 |
| frame (depth) | 929 |
| frame_under full | 5191 |
| frame_under none | 439 |
| frame_under small | 1681 |
| rrect 230x140 r12 | 1287 |
| rrect ring 230x140 r12 | 963 |
| rrect smooth paint 230x140 | 1590 |
| shadow 230x140 blur16 | 4882 |

**Carts**

| cart | fps (diag off) | worst window | fps (diag on) | phase ms (diag on) |
|---|---|---|---|---|
| Brick Siege | 50.3 → 49.8 | 49.5 | 44.5 → 45.0 | 15/0/0/9/5 → 16/0/2/9/4 |
| Brick Siege Lua | 55.4 → 54.6 | 54.2 → 52.8 | 50.0 | 13/0/2/7/4 → 14/0/2/8/4 |
| Sakura | 30.0 | 29.8 | 30.0 | 13/0/3/7/3 |
| Sakura Lua | 30.0 | 29.8 | 30.0 | 13/0/3/7/3 |
| Hop Quest | 57.6 → 56.8 | 56.2 → 56.5 | 53.0 → 52.0 | 12/0/2/7/3 → 13/0/2/7/4 |
| Sky Run | 59.5 | 56.4 → 59.4 | 55.0 | 11/0/1/7/3 → 12/0/1/7/4 |
| Letter Blitz | 45.5 → 44.7 | 45.2 → 44.3 | 42.0 → 41.0 | 17/0/1/12/4 |
| Star Catcher | 62.8 → 62.2 | 61.8 → 60.2 | 58.0 → 57.0 | 10/0/1/6/4 → 11/0/1/6/4 |



### Guition P4 (`guition_p4`)

Image `dc01101c`, build headroom 1669 KiB (was 2061, -392).

**Shell**

| scenario | frames | median ms | Δ median | p90 ms | max ms | top layers (median ms) | PERF diag | flag |
|---|---|---|---|---|---|---|---|---|
| home/desk idle | 0 | - |  | - | - |  | loop 62 → 62.5, busy 1, draw 5, wmw 2, fence 0, gc 0/0ms max 0ms |  |
| system menu open | 3 | 264 → 260 | -4 | 265 → 267 | 265 → 267 | launcher 71ms, windows 3ms, cursor 0ms |  |  |
| system menu idle | 0 | - |  | - | - |  | loop 62 → 63, busy 1, draw 41, wmw 2, fence 0, gc 0/0ms max 0ms |  |
| app open: Calc | 1 | 182 → 175 | -7 | 182 → 175 | 182 → 175 | launcher 123ms, windows 50ms, cursor 0ms |  |  |
| app idle: Calc | 0 | - |  | - | - |  | loop 62.5 → 62, busy 3.5 → 4, draw 49 → 51, wmw 43 → 45, fence 0, gc 1/70ms max 70ms |  |
| app drag: Calc | 21 | 31 | +0 | 40 → 41 | 43 | windows 26ms, launcher 2ms, cursor 0ms | loop 47 → 51.5, busy 11 → 9, draw 30, wmw 33 → 26, fence 2.4 → 2, gc 1/70ms max 70ms |  |
| window drag: Calc | 61 | 22 | +0 | 24 → 25 | 102 → 108 | windows 11ms, launcher 9ms, cursor 0ms | loop 45 → 41, busy 15 → 18, draw 22 → 33, wmw 11 → 46, fence 3.8 → 6, gc 2/140ms max 70ms |  |
| app open: Settings | 1 | 177 → 182 | +5 | 177 → 182 | 177 → 182 | launcher 125ms, windows 55ms, cursor 0ms |  |  |
| app idle: Settings | 0 | - |  | - | - |  | loop 62 → 61.5, busy 3 → 3.5, draw 44, wmw 51 → 54, fence 0, gc 1/71ms max 71ms |  |
| app drag: Settings | 28 | 35 → 33 | -2 | 46 → 48 | 51 | windows 28ms, launcher 2ms, cursor 0ms | loop 40 → 46, busy 16 → 12, draw 36 → 36.5, wmw 40 → 35, fence 3 → 2.2, gc 2/142ms max 72ms |  |
| window drag: Settings | 61 | 24 → 25 | +1 | 26 | 115 → 113 | windows 12ms, launcher 9ms, cursor 0ms | loop 42 → 37, busy 17 → 22, draw 29 → 45, wmw 12 → 52, fence 4.7 → 6.2, gc 2/146ms max 73ms | loop -12% |
| app open: Files | 2 | 285 → 298 | +13 | 285 → 298 | 285 → 298 | windows 174ms, launcher 122ms, cursor 0ms |  |  |
| app idle: Files | 0 | - |  | - | - |  | loop 62 → 63, busy 4 → 3.5, draw 49 → 51, wmw 71 → 74, fence 0, gc 1/72ms max 72ms |  |
| app drag: Files | 28 | 56 → 53 | -3 | 71 → 131 | 127 → 139 | windows 48ms, launcher 2ms, cursor 0ms | loop 32 → 36, busy 23 → 19, draw 68 → 65, wmw 64 → 68, fence 2.4 → 1.7, gc 3/222ms max 74ms |  |
| window drag: Files | 61 | 26 → 27 | +1 | 27 → 28 | 143 | windows 13ms, launcher 10ms, cursor 0ms | loop 39 → 39.5, busy 20 → 18.5, draw 41 → 39.5, wmw 78 → 79, fence 14.6 → 9.9, gc 3/223ms max 75ms |  |
| app open: Appearance | 1 | 311 → 330 | +19 | 311 → 330 | 311 → 330 | windows 205ms, launcher 122ms, cursor 0ms |  | 19→20 frames at 60 Hz |
| app idle: Appearance | 0 | - |  | - | - |  | loop 63 → 62, busy 3, draw 69 → 75, wmw 173 → 204, fence 0, gc 0/0ms max 0ms |  |
| app drag: Appearance | 28 | 141 → 154 | +13 | 177 → 249 | 228 → 296 | windows 147ms, launcher 4ms, cursor 0ms | loop 19 → 6, busy 85 → 169, draw 146.5 → 157, wmw 134.5 → 239, fence 1.5 → 1.6, gc 2/173ms max 87ms | 9→10 frames at 60 Hz; loop -68% |
| window drag: Appearance | 61 | 78 | +0 | 82 → 96 | 240 → 275 | launcher 23ms, windows 15ms, cursor 0ms | loop 12 → 10, busy 84 → 97, draw 83 → 89, wmw 54 → 69.5, fence 2.7 → 2.4, gc 1/98ms max 98ms | loop -17% |
| app open: Storybook | 1 | 217 → 195 | -22 | 217 → 195 | 217 → 195 | launcher 122ms, windows 70ms, cursor 0ms |  |  |
| app idle: Storybook | 0 | - |  | - | - |  | loop 61 → 63, busy 3 → 2, draw 108 → 114, wmw 78 → 69, fence 0, gc 0/0ms max 0ms |  |
| app drag: Storybook | 26 → 28 | 31 → 38 | +7 | 32 → 67 | 84 → 68 | windows 31ms, launcher 3ms, cursor 0ms | loop 47.5 → 40, busy 11 → 16, draw 34 → 44, wmw 24 → 44.5, fence 1.8 → 2.9, gc 0/0ms max 0ms | +23%; 2→3 frames at 60 Hz; loop -16% |
| window drag: Storybook | 61 | 78 → 55 | -23 | 81 → 55 | 146 → 138 | launcher 17ms, windows 13ms, cursor 0ms | loop 12 → 16.5, busy 85 → 59, draw 67 → 32.5, wmw 55 → 13.5, fence 2.8 → 3.8, gc 1/87ms max 87ms |  |
| app open: Get Carts | 1 | 8360 → 10312 | +1952 | 8360 → 10312 | 8360 → 10312 | windows 10180ms, launcher 129ms, cursor 0ms |  | +23%; 502→619 frames at 60 Hz |
| app idle: Get Carts | 0 | - |  | - | - |  | loop 63 → 62, busy 2 → 3, draw 75 → 74, wmw 41 → 176, fence 0, gc 0/0ms max 0ms |  |
| app drag: Get Carts | 26 → 28 | 22 → 55 | +33 | 23 → 84 | 39 → 86 | windows 49ms, launcher 3ms, cursor 0ms | loop 55 → 40, busy 8 → 15.5, draw 23 → 60, wmw 17 → 62, fence 2.5 → 2, gc 1/103ms max 103ms | +150%; 2→4 frames at 60 Hz; loop -27% |
| window drag: Get Carts | 61 | 24 → 54 | +30 | 25 → 55 | 106 → 155 | launcher 18ms, windows 13ms, cursor 0ms | loop 41 → 26, busy 18 → 31, draw 28.5 → 36, wmw 28.5 → 14, fence 4.6 → 3.2, gc 1/99ms max 99ms | +125%; 2→4 frames at 60 Hz; loop -37% |
| app open: Paint | 1 | 236 → 235 | -1 | 236 → 235 | 236 → 235 | launcher 123ms, windows 109ms, cursor 0ms |  |  |
| Paint idle | 0 | - |  | - | - |  | loop 62.5 → 62, busy 3.5 → 3, draw 54 → 67, wmw 108 → 52, fence 0, gc 0/0ms max 0ms |  |
| Paint stroke | 41 | 70 → 15 | -55 | 72 → 15 | 113 → 105 | windows 10ms, launcher 3ms, cursor 0ms | loop 28 → 49.5, busy 27 → 11.5, draw 68 → 21, wmw 64 → 53.5, fence 2.4 → 2.3, gc 1/168ms max 168ms |  |
| window drag: PROJECTS | 61 | 78 → 79 | +1 | 82 → 96 | 185 → 196 | launcher 23ms, windows 15ms, cursor 0ms | loop 19 → 12, busy 58 → 81, draw 77.5 → 78, wmw 56 → 95.5, fence 2.7 → 2.5, gc 0/0ms max 0ms | loop -37% |
| Notes typing (1 key / 4 frames) | 182 → 0 | 15 → - |  | 16 → - | 17 → - |  | loop 47 → 3, busy 21 → 359, draw 14 → 100, wmw 38 → -, fence 10.1 → 0, gc 12/3000ms max 250ms | loop -94% |
| Notes idle (editor open) | 111 → 0 | 15 → - |  | 16 → - | 806 → - |  | loop 49 → 3, busy 20 → 358, draw 14 → 131, wmw 38 → 77, fence 10.4 → 0, gc 12/2960ms max 248ms | loop -94% |
| editor open | 1 | 227 → 220 | -7 | 227 → 220 | 227 → 220 | windows 215ms, launcher 1ms, cursor 0ms |  |  |
| editor tab switch: Config | 1 | 148 → 216 | +68 | 148 → 216 | 148 → 216 | windows 212ms, launcher 1ms, cursor 0ms |  | +46%; 9→13 frames at 60 Hz |
| editor tab idle: Config | 0 | - |  | - | - |  | loop 62 → 60, busy 5, draw 96 → 144, wmw 90 → 216, fence 0, gc 0/0ms max 0ms |  |
| editor tab switch: Blocks | 2 | 159 → 333 | +174 | 159 → 333 | 159 → 333 | windows 329ms, launcher 2ms, cursor 0ms |  | +109%; 10→20 frames at 60 Hz |
| editor tab idle: Blocks | 0 | - |  | - | - |  | loop 58 → 57, busy 5 → 8, draw 101 → 155, wmw 122 → 220, fence 0, gc 1/276ms max 276ms |  |
| editor tab switch: Code | 2 → 1 | 148 → 242 | +94 | 148 → 242 | 148 → 242 | windows 238ms, launcher 1ms, cursor 0ms |  | +64%; 9→15 frames at 60 Hz |
| editor tab idle: Code | 0 | - |  | - | - |  | loop 62 → 57, busy 3.5 → 8, draw 104 → 164, wmw 120 → 214, fence 0, gc 1/278ms max 278ms |  |
| editor tab switch: Sprites | 2 | 544 → 740 | +196 | 544 → 740 | 544 → 740 | windows 734ms, launcher 2ms, cursor 0ms |  | +36%; 33→45 frames at 60 Hz |
| editor tab idle: Sprites | 0 | - |  | - | - |  | loop 62 → 60.5, busy 3 → 5, draw 114 → 175, wmw 168 → 237, fence 0, gc 0/0ms max 0ms |  |
| editor tab switch: Map | 1 → 2 | 6797 → 254 | -6543 | 6797 → 254 | 6797 → 254 | windows 250ms, launcher 1ms, cursor 0ms |  |  |
| editor tab idle: Map | 0 | - |  | - | - |  | loop 63 → 61, busy 3 → 5, draw 119 → 185, wmw 145 → 237, fence 0, gc 0/0ms max 0ms |  |
| editor tab switch: Scene | 2 | 137 → 212 | +75 | 137 → 212 | 137 → 212 | windows 206ms, launcher 1ms, cursor 1ms |  | +55%; 9→13 frames at 60 Hz |
| editor tab idle: Scene | 0 | - |  | - | - |  | loop 62.5 → 56, busy 3 → 7, draw 118 → 186, wmw 109 → 193, fence 0, gc 1/289ms max 289ms | loop -10% |
| editor tab switch: Music | 2 | 94 → 212 | +118 | 94 → 212 | 94 → 212 | windows 208ms, launcher 1ms, cursor 0ms |  | +126%; 6→13 frames at 60 Hz |
| editor tab idle: Music | 0 | - |  | - | - |  | loop 62 → 61, busy 3 → 4, draw 112 → 187, wmw 73 → 192, fence 0, gc 0/0ms max 0ms |  |
| window drag: Editor | 61 → 47 | 80 → 163 | +83 | 84 → 164 | 156 → 212 | windows 159ms, launcher 1ms, cursor 0ms | loop 11 → 8, busy 88 → 131, draw 75 → 159, wmw 59 → 157.5, fence 2.7 → 1.4, gc 0/0ms max 0ms | +104%; 5→10 frames at 60 Hz; loop -27% |
| editor Code scroll | 26 | 175 | new | 178 | 225 | windows 170ms, launcher 1ms, cursor 0ms | loop 5, busy 188, draw 168, wmw 163, fence 1.3, gc 0/0ms max 0ms |  |
| editor sprite pickers open | 3 | 330 | new | 542 | 542 | windows 322ms, launcher 1ms, cursor 0ms |  |  |
| editor sprite pickers idle | 0 | - | new | - | - |  | loop 56, busy 10, draw 194, wmw 321, fence 0, gc 1/306ms max 306ms |  |
| editor workspace: settings | 1 | 228 | new | 228 | 228 | windows 224ms, launcher 1ms, cursor 0ms |  |  |
| editor workspace idle: settings | 0 | - | new | - | - |  | loop 62, busy 9, draw 244, wmw 526, fence 0, gc 0/0ms max 0ms |  |
| editor workspace: code | 1 | 224 | new | 224 | 224 | windows 220ms, launcher 0ms, cursor 0ms |  |  |
| editor workspace idle: code | 0 | - | new | - | - |  | loop 59, busy 12, draw 239, wmw 209, fence 0, gc 1/307ms max 307ms |  |
| editor workspace: art | 1 | 255 | new | 255 | 255 | windows 252ms, launcher 1ms, cursor 0ms |  |  |
| editor workspace idle: art | 0 | - | new | - | - |  | loop 63, busy 8, draw 240, wmw 243, fence 0, gc 0/0ms max 0ms |  |
| editor workspace: world | 1 | 211 | new | 211 | 211 | windows 207ms, launcher 0ms, cursor 0ms |  |  |
| editor workspace idle: world | 0 | - | new | - | - |  | loop 63, busy 8, draw 233, wmw 193, fence 0, gc 0/0ms max 0ms |  |
| editor workspace: sound | 1 | 208 | new | 208 | 208 | windows 204ms, launcher 1ms, cursor 0ms |  |  |
| editor workspace idle: sound | 0 | - | new | - | - |  | loop 63, busy 8, draw 228, wmw 197, fence 0, gc 0/0ms max 0ms |  |
| editor workspace: settings | 1 | 230 | new | 230 | 230 | windows 226ms, launcher 0ms, cursor 0ms |  |  |
| editor workspace idle: settings | 0 | - | new | - | - |  | loop 63, busy 8, draw 226, wmw 214, fence 0, gc 0/0ms max 0ms |  |
| editor Play (the playtest docks) | 236 | 7 | new | 8 | 926 | windows 196ms, launcher 1ms, cursor 0ms |  |  |
| editor playtest running beside the Editor | 190 | 7 | new | 8 | 9 |  | loop 62, busy 10, draw 6, wmw 87, fence 13.9, gc 0/0ms max 0ms |  |
| app open: My Art | 1 | 238 | new | 238 | 238 | launcher 126ms, windows 109ms, cursor 0ms |  |  |
| app idle: My Art | 0 | - | new | - | - |  | loop 62, busy 3, draw 29, wmw 105, fence 0, gc 0/0ms max 0ms |  |
| app drag: My Art | 28 | 69 | new | 100 | 100 | windows 63ms, launcher 3ms, cursor 0ms | loop 29, busy 25, draw 66, wmw 61, fence 2.1, gc 0/0ms max 0ms |  |
| window drag: My Art | 61 | 55 | new | 56 | 167 | launcher 17ms, windows 14ms, cursor 0ms | loop 27, busy 30, draw 35, wmw 14, fence 3.2, gc 0/0ms max 0ms |  |
| system menu move (6 rows) | 6 | 253 | new | 253 | 253 | sysmenu 188ms, launcher 58ms, windows 2ms | loop 32, busy 21, draw 198, wmw 2, fence 0, gc 0/0ms max 0ms |  |
| window drag: Paint | 61 | 56 | new | 57 | 176 | launcher 18ms, windows 15ms, cursor 0ms | loop 23, busy 37, draw 37, wmw 15, fence 3, gc 0/0ms max 0ms |  |
| Paint strokes, 27 s (the collector's stops) | 486 | 50 | new | 51 | 740 | windows 41ms, launcher 3ms, cursor 0ms a collection every 32.7 s | loop 16, busy 60, draw 46.5, wmw 41, fence 4.2, gc 1/325ms max 325ms |  |
| ui page idle: UI Page Py | 168 | 13 | new | 14 | 14 |  | loop 53, busy 18, draw 12, wmw 35, fence 13.5, gc 0/0ms max 0ms |  |
| ui page held arrow: UI Page Py | 203 | 13 | new | 13 | 14 |  | loop 52.5, busy 18.5, draw 12, wmw 35, fence 12.7, gc 0/0ms max 0ms |  |
| ui page idle: UI Page Lua | 168 | 13 | new | 13 | 18 |  | loop 53, busy 18, draw 12, wmw 35, fence 12.2, gc 0/0ms max 0ms |  |
| ui page held arrow: UI Page Lua | 203 | 13 | new | 13 | 15 |  | loop 53, busy 18, draw 12, wmw 35, fence 12, gc 0/0ms max 0ms |  |
| pause menu open (over Star Catcher) | 4 | 289 | new | 295 | 295 | launcher 73ms, windows 23ms, cursor 1ms |  |  |
| pause menu idle | 0 | - | new | - | - |  | loop 62, busy 1, draw 49, wmw 24, fence 0, gc 0/0ms max 0ms |  |
| pause menu move (6 rows) | 6 | 274 | new | 274 | 274 | pause 185ms, launcher 56ms, windows 24ms | loop 32.5, busy 22.5, draw 197, wmw 24, fence 0, gc 0/0ms max 0ms |  |
| Resume: the cart's frames after it | 78 | 7 | new | 8 | 183 | launcher 143ms, windows 31ms, cursor 0ms first frames [161, 183, 33] ms |  |  |
| home: home idle | 0 | - |  | - | - |  |  |  |
| home: home drag-scroll (slow) | 41 → 54 | 41 → 45 | +4 | 53 → 49 | 167 → 169 | launcher 42ms, cursor 0ms |  |  |
| home: fling: frames until idle | 0 → 6 | - → 42 | was 0 frames | - → 164 | - → 164 | launcher 39ms, cursor 0ms |  |  |
| home: idle after the fling | 0 | - |  | - | - |  |  |  |
| home: five short flicks | 25 → 112 | 55 → 44 | -11 | 169 → 57 | 172 → 164 | launcher 41ms, cursor 0ms |  |  |
| home: held-key glide (12 presses right) | 12 → 24 | 171 → 133 | -38 | 173 → 174 | 174 → 182 | launcher 129ms, cursor 0ms |  |  |
| home: idle after the glide | 0 | - |  | - | - |  |  |  |
| home: tab switch (x4) | 4 | 178 → 172 | -6 | 179 → 174 | 179 → 174 | launcher 169ms, cursor 0ms |  |  |
| home: home idle, live wallpaper moybyte.ocean_desktop | 26 | 112 → 111 | -1 | 112 | 113 → 117 | launcher 107ms, cursor 0ms |  |  |
| home: home drag, live wallpaper moybyte.ocean_desktop | 64 → 63 | 108 → 109 | +1 | 111 | 119 → 114 | launcher 105ms, cursor 0ms |  |  |
| default run: edit thrash (held, 6 changes) | 7 | 566 → 596 | +30 | 814 → 614 | 814 → 614 | windows 324ms, launcher 213ms, cursor 0ms |  | 34→36 frames at 60 Hz |
| default run: switch from store | 1 | 116 → 117 | +1 | 116 → 117 | 116 → 117 | launcher 110ms, windows 4ms, cursor 0ms |  | 7→8 frames at 60 Hz |
| default run: switch to a seed | 1 | 242 → 212 | -30 | 242 → 212 | 242 → 212 | launcher 206ms, windows 3ms, cursor 1ms |  |  |
| default run: cold switch from store | 1 | 102 → 98 | -4 | 102 → 98 | 102 → 98 | launcher 92ms, windows 4ms, cursor 0ms |  |  |
| default run: cold switch to a seed | 1 | 241 → 213 | -28 | 241 → 213 | 241 → 213 | launcher 207ms, windows 3ms, cursor 0ms |  |  |
| default run: projects window drag-scroll | 31 | 66 → 67 | +1 | 88 → 135 | 188 → 432 | windows 60ms, launcher 3ms, cursor 0ms |  | 4→5 frames at 60 Hz |
| default run: projects window tap card (opens Editor) | 2 | 120 → 134 | +14 | 120 → 134 | 120 → 134 | windows 128ms, launcher 3ms, cursor 0ms |  | +12%; 8→9 frames at 60 Hz |
| default run: settings scroll drag | 28 | 36 → 35 | -1 | 65 → 63 | 177 → 199 | windows 30ms, launcher 2ms, cursor 0ms |  |  |
| default run: settings tap row | 4 | 47 → 50 | +3 | 47 → 51 | 47 → 51 | windows 45ms, launcher 2ms, cursor 0ms |  |  |
| default run: window drag (settings) | 61 | 79 → 94 | +15 | 80 → 96 | 171 → 186 | windows 82ms, launcher 10ms, cursor 0ms |  | +19%; 5→6 frames at 60 Hz |
| default run: app drag: files | 23 | 55 → 52 | -3 | 69 → 72 | 210 → 235 | windows 47ms, launcher 2ms, cursor 0ms |  |  |
| default run: window drag: files | 61 | 108 → 128 | +20 | 109 → 129 | 223 → 240 | windows 113ms, launcher 12ms, cursor 0ms |  | +19%; 7→8 frames at 60 Hz |
| default run: window drag: artwork | 61 | 79 → 56 | -23 | 83 → 58 | 178 → 179 | launcher 18ms, windows 15ms, cursor 0ms |  |  |
| default run: app drag: calc | 21 | 32 | +0 | 52 | 115 → 121 | windows 26ms, launcher 2ms, cursor 0ms |  |  |
| default run: window drag: calc | 61 | 22 → 23 | +1 | 24 → 25 | 104 → 112 | windows 11ms, launcher 9ms, cursor 0ms |  |  |
| default run: app drag: storybook | 21 → 23 | 32 → 38 | +6 | 85 → 70 | 152 → 146 | windows 31ms, launcher 3ms, cursor 0ms |  | +19%; 2→3 frames at 60 Hz |
| default run: window drag: storybook | 61 | 78 → 54 | -24 | 83 → 56 | 149 → 138 | launcher 17ms, windows 14ms, cursor 0ms |  |  |
| default run: app drag: appearance | 22 | 168 → 157 | -11 | 273 → 282 | 1010 → 745 | windows 150ms, launcher 4ms, cursor 0ms |  |  |
| default run: window drag: appearance | 61 | 79 | +0 | 98 → 83 | 697 → 267 | launcher 23ms, windows 16ms, cursor 0ms |  |  |
| default run: library drag-scroll  [reference] | 46 → 45 | 44 → 45 | +1 | 58 → 55 | 172 → 167 | launcher 42ms, cursor 0ms |  |  |
| default run: PLAY, three windows parked | 2 | 274 → 277 | +3 | 274 → 277 | 274 → 277 | launcher 274ms, windows 116ms, cursor 0ms |  |  |
| default run: X, three windows back | 2 | 346 → 334 | -12 | 346 → 334 | 346 → 334 | launcher 216ms, windows 116ms, cursor 0ms |  |  |
| default run: X, one stamp released | 2 | 348 → 334 | -14 | 348 → 334 | 348 → 334 | launcher 214ms, windows 117ms, cursor 0ms |  |  |
| default run: library idle, live wallpaper moybyte.ocean_desktop (desk parked) | 26 | 110 → 111 | +1 | 111 → 113 | 113 → 114 | launcher 108ms, cursor 0ms |  |  |
| repaint run: repaint: settings | 114 | 45 | new | 46 | 124 | windows 40ms, launcher 2ms, cursor 0ms |  |  |
| repaint run: repaint: files | 81 | 66 | new | 69 | 146 | windows 61ms, launcher 3ms, cursor 0ms |  |  |
| repaint run: repaint: calc | 131 | 39 | new | 40 | 116 | windows 33ms, launcher 2ms, cursor 0ms |  |  |
| repaint run: repaint: appearance | 29 | 196 | new | 215 | 271 | windows 188ms, launcher 4ms, cursor 0ms |  |  |
| repaint run: repaint: storybook | 83 | 61 | new | 62 | 134 | windows 53ms, launcher 4ms, cursor 0ms |  |  |
| repaint run: repaint: getcarts | 71 | 75 | new | 78 | 88 | windows 68ms, launcher 4ms, cursor 0ms |  |  |
| repaint run: repaint: artwork | 119 | 40 | new | 41 | 115 | windows 33ms, launcher 4ms, cursor 0ms |  |  |
| repaint run: repaint: myart | 56 | 95 | new | 98 | 172 | windows 88ms, launcher 4ms, cursor 0ms |  |  |
| repaint run: repaint: editor:code | 0 | - | new | - | - |  |  |  |
| popovers: desk idle, three windows | 0 | - | new | - | - |  |  |  |
| popovers: popover open: menu, over windows | 2 | 386 | new | 386 | 386 | sysmenu 188ms, windows 116ms, launcher 77ms |  |  |
| popovers: popover navigate x4: menu, over windows | 8 | 11 | new | 26 | 26 |  |  |  |
| popovers: popover idle: menu, over windows | 0 | - | new | - | - |  |  |  |
| popovers: popover close: menu, over windows | 2 | 194 | new | 194 | 194 | windows 116ms, launcher 73ms, cursor 0ms |  |  |
| popovers: popover open: clock, over windows | 2 | 27 | new | 27 | 27 |  |  |  |
| popovers: popover navigate x4: clock, over windows | 8 | 11 | new | 12 | 12 |  |  |  |
| popovers: popover idle: clock, over windows | 0 | - | new | - | - |  |  |  |
| popovers: popover close: clock, over windows | 2 | 8 | new | 8 | 8 |  |  |  |
| popovers: popover open: battery, over windows | 2 | 11 | new | 11 | 11 |  |  |  |
| popovers: popover navigate x4: battery, over windows | 2 | 5 | new | 5 | 5 |  |  |  |
| popovers: popover idle: battery, over windows | 0 | - | new | - | - |  |  |  |
| popovers: popover close: battery, over windows | 2 | 5 | new | 5 | 5 |  |  |  |
| popovers: window drag (files)  [reference] | 61 | 76 | new | 77 | 186 | windows 60ms, launcher 12ms, cursor 0ms |  |  |
| popovers: playtest alone  [reference] | 189 | 7 | new | 8 | 9 |  |  |  |
| popovers: popover open: menu, over playtest | 4 | 1161 | new | 1180 | 1180 | launcher 874ms, sysmenu 191ms, windows 105ms |  |  |
| popovers: popover navigate x4: menu, over playtest | 6 | 1174 | new | 1175 | 1175 | launcher 868ms, sysmenu 191ms, windows 104ms |  |  |
| popovers: popover idle: menu, over playtest | 3 | 1174 | new | 1177 | 1177 | launcher 868ms, sysmenu 191ms, windows 103ms |  |  |
| popovers: popover close: menu, over playtest | 3 | 1173 | new | 1174 | 1174 | launcher 867ms, sysmenu 191ms, windows 104ms |  |  |
| popovers: popover open: clock, over playtest | 65 | 25 | new | 25 | 42 |  |  |  |
| popovers: popover navigate x4: clock, over playtest | 96 | 25 | new | 26 | 30 |  |  |  |
| popovers: popover idle: clock, over playtest | 108 | 25 | new | 25 | 26 |  |  |  |
| popovers: popover close: clock, over playtest | 114 | 7 | new | 8 | 25 |  |  |  |
| popovers: popover open: battery, over playtest | 73 | 22 | new | 22 | 26 |  |  |  |
| popovers: popover navigate x4: battery, over playtest | 108 | 22 | new | 23 | 24 |  |  |  |
| popovers: popover idle: battery, over playtest | 121 | 22 | new | 23 | 23 |  |  |  |
| popovers: popover close: battery, over playtest | 114 | 7 | new | 8 | 22 |  |  |  |
| popovers: dirty frame, same minute | 1 | 175 | new | 175 | 175 | windows 117ms, launcher 56ms, cursor 0ms |  |  |
| popovers: minute boundary frame | 1 | 176 | new | 176 | 176 | windows 116ms, launcher 58ms, cursor 0ms |  |  |
| desk scale: desk idle, three windows, 1x | 0 | - | new | - | - |  |  |  |
| desk scale: window drag (settings), 1x | 61 | 75 | new | 76 | 166 | windows 61ms, launcher 11ms, cursor 0ms |  |  |
| desk scale: files scroll, 1x | 26 | 27 | new | 149 | 938 | windows 4ms, launcher 3ms, cursor 0ms |  |  |
| desk scale: desk idle, three windows, 1x | 0 | - | new | - | - |  |  |  |
| desk scale: window drag (settings), 1x | 61 | 94 | new | 97 | 188 | windows 62ms, launcher 29ms, cursor 0ms |  |  |
| desk scale: files scroll, 1x | 26 | 27 | new | 163 | 272 | launcher 3ms, windows 3ms, cursor 0ms |  |  |

**Memory**

- after boot (desk): psram free 14421K → 14409K (-12K), largest 14336K, low-water 14404K; sram free 185K (+0K), largest 96K, low-water 183K; dma free 150K → 149K (-1K), largest 96K, low-water 148K; gc heap holds 1023K, live 641K → 701K, 5 areas; python heap after collect: live 641K → 701K free 358K → 297K
- editor open: psram free 5131K → 1080K (-4051K), largest 880K, low-water 1080K; sram free 168K (+0K), largest 80K, low-water 167K; dma free 132K (+0K), largest 80K, low-water 131K; gc heap holds 8184K, live 2342K → 2677K, 8 areas; python heap after collect: live 2342K → 2677K free 5653K → 5318K
- after the home's carousel: psram free - → 4638K, largest 1984K, low-water 1080K; sram free - → 168K, largest 80K, low-water 149K; dma free - → 132K, largest 80K, low-water 113K; gc heap holds - → 8184K, live - → 3484K, - → 8 areas; python heap after collect: live - → 3484K free - → 4511K

**--painter** (us a call)

| part | surface us/call | sprite us/call |
|---|---|---|
| button 96x32 (9-slice) | 98 | 179 |
| window frame 230x110 (9-slice + 3 title buttons) | 1026 | 1009 |

| shape (Moy Day) | us/call |
|---|---|
| cast card 96x96 | 1198 |
| frame (depth) | 427 |
| frame_under full | 2356 |
| frame_under none | 248 |
| frame_under small | 807 |
| rrect 230x140 r12 | 529 |
| rrect ring 230x140 r12 | 563 |
| rrect smooth paint 230x140 | 661 |
| shadow 230x140 blur16 | 2210 |

**Carts**

| cart | fps (diag off) | worst window | fps (diag on) | phase ms (diag on) |
|---|---|---|---|---|
| Brick Siege | 62.5 | 62.5 | 62.5 | 7/1/0/4/2 → 8/1/1/5/2 |
| Brick Siege Lua | 62.5 | 62.5 | 62.5 | 8/1/2/3/3 |
| Sakura | 29.9 | 29.9 | 30.0 | 12/1/3/5/3 |
| Sakura Lua | 29.9 | 29.9 | 30.0 | 12/1/3/5/3 |
| Hop Quest | 57.3 → 57.1 | 57.3 → 57.0 | 55.0 | 11/1/1/7/3 |
| Sky Run | 58.5 → 58.3 | 58.4 → 58.3 | 56.0 | 11/1/0/7/3 → 10/2/0/7/3 |
| Letter Blitz | 48.9 → 49.8 | 48.8 → 49.4 | 47.0 | 14/1/1/10/3 |
| Star Catcher | 62.5 | 62.5 | 63.0 | 6/1/1/3/2 |



The four boards' tables are on #66.
