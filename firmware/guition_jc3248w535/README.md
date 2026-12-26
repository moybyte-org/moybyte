# Moybyte on the Guition JC3248W535 (ESP32-S3, 3.5" 320x480)

The third board and the first provisioned through the #202 port kit
(`docs/board_port_guide.md` is the walk a port takes; #202 is the living
status). A ~$15-class smart display: same chip as
the T-Deck, a **new port class** on every other axis -- QSPI panel
(AXS15231B, not an ST7789 over plain SPI), touch on the same controller
(no keyboard, no trackball), and a 320x480 PORTRAIT console on the
fullscreen tier, held upright as a handheld: the game in the glass's top
half and the touch pad, or the on-screen keyboard, in the lower half.
Settings' Screen turns it to a 480x320 LANDSCAPE console at the next start
(board.toml's `[panel] orientations`).

## Hardware facts (pin provenance: the owner's working ESPHome definition,
`~/Documents/Work/esphome/JC3248W535.yaml` -- pins verified on the physical
board; tuning deliberately not copied, see `boards/.../sdkconfig.board`)

| subsystem | facts |
|---|---|
| panel | AXS15231B, 320x480 portrait-native, QSPI @ 40MHz: CLK 47, D0 21, D1 48, D2 40, D3 39, CS 45. No reset GPIO. MADCTL MV is DEAD on this glass (tested 0x60 + 0x20 live, both scramble; Arduino_GFX writes the bit, the LVGL-forum reports match ours) -- so the console's size is the kernel's screen this start (`moy_kernel_screen_w`/`_h`, `native/moy_kernel/moy_screen.h`): 320x480 PORTRAIT, the board's own (`MOY_KERNEL_PANEL_W`/`_H`, mpconfigboard.h) and the default since 2026-12, ships straight through; 480x320 LANDSCAPE (the owner's call of 2026-08-18, Settings' Screen since 2026-12) is turned in moy_axs's band copy, and the touch map with it (`moy_touch_map_turn`). The installer draws the board's own. |
| touch | AXS15231 (same bridge), I2C0 SDA 4 / SCL 8, addr 0x3B. Raw coords are portrait panel coords (driver: the kernel's `native/moy_input/moy_touchdev.c`, knobs in board.toml's `[profile.touch]`, turned with a turned screen). |
| backlight | GPIO1, active high, an LEDC PWM channel at the kernel's level (`native/moy_glass/moy_light_ledc.h`): Settings' Brightness and the idle ladder's dim rung. |
| battery | ADC GPIO5, divider ~1.72x (unwired here yet). |
| flash/PSRAM | 16MB quad flash in QIO (2026-12-09, #320); octal PSRAM. BOTH at 120MHz since 2026-08-19 (the T-Deck's experimental MSPI profile, A/B'd on this glass with the numbers in #66; needs the #169 retune patch, applied by build.sh). |
| SD | TF slot VERIFIED on glass (2026-08-20): SPI3, CS 10 / MOSI 11 / SCLK 12 / MISO 13 (f1atb's field guide, confirmed by mount); the panel is QSPI on SPI2, so **nothing shares the card's host**. **A card that mounts IS the cart store**: `moy_runtime.tf_card` opens it (`moy_sd.up()`, native/moy_sd's C from the board.toml `spi3` row, on SPI3, the bus initialised once and never torn down, and the store's card volume over it, `moy_store.card`, with the T-Deck's sector cache) and `device/card_store.py` mounts it once at boot, as on the P4s, whose README carries the rest of that arrangement (the fallback, the verdict in `card_store.STATUS`, the exFAT build flag, what stays internal). The store is `/sd/moybyte/carts` and the documents beside it (`system.json`, `wifi.json` with the WiFi passwords, `shared.moygfx`) are `/sd/moybyte/*`; the card's root, and the `/sd/carts` of builds before 2026-10-05, are not read. FAT12/16/32 and exFAT mount. THE TRAP: SPI slot numbers (`machine.SDCard`'s) map INVERTED to host numbers -- **slot=2 is SPI3 = host 2, slot=3 is SPI2 (the panel's bus)**; `moy_sd`'s C takes the HOST, `SPI3_HOST` (2). A card that will not mount leaves the bus up for the next try; nothing tears it down. Boot output is DROPPED until a serial host attaches (#201), hence the verdict. An update goes through the installer in `factory` (#385, `native/moy_installer`): the OS stages the image on the card (`update/new.bin` and its manifest), or with no card hands the installer the manifest to fetch over WiFi itself; the installer writes the one slot. |
| audio | speaker header exists; amp/pins UNVERIFIED -- stage 5 is open. |
| USB | the S3's native USB-Serial/JTAG (303a:1001). Console primary per #201, so serial RX works under the desktop. |

## The panel path

**The game fold + the game window** (2026-08-19, #190's cousin, then the
owner's bezel insight the same evening): on a play frame the game composite
never touches the root framebuffer -- `DeviceCanvas.blit_game`'s existing
#190 plumbing arms `moy_axs`, whose flush synthesizes every band from the
scratch snapshot directly. **Any integer scale**, the latch and both gathers
living in the shared `native/moy_flush/moy_fold`: folding scale 1 alone would
drop a cart-declared small canvas -- a 128px PICO-8 port at 2x on this
glass -- back onto a full-root CPU composite every frame, which is the case the
port exists for. And because the bezels never change while the
panel's GRAM persists, only the FIRST folded flush ships full-screen (laying
the bezels); every steady play frame after it arms CASET/RASET to the game's
physical rectangle (8-aligned: 320x240 in the top half upright, 240x320 turned) and ships the game alone (upright only a game that stands on
those lines, so the console puts it on one: `wm.window_line`) -- the
T-Deck's exact payload at a quarter of this bus's full-frame time. Proven
byte-identical to the composite path on the device itself
(`moy_axs.fold_test`, both passes, 0 mismatched bytes); `fold_stats`'
windowed counter tracks folded flushes 1:1 minus the bezel-layers. Overlays
disarm through the shared frame walk and pay the old cost. **The snapshot
into that scratch is the GDMA engine's since 2026-09-08** (`moy_fold_arm_snap`,
`moy_fold.h`): the 153,600 B PSRAM-to-PSRAM copy was 5.1 ms of every native
play frame on this board -- the whole game-to-system composite, because here the
game canvas is a separate raster from the glass -- and started at `blit_game`
it lands before the cart's next tick (`sync_back` fences it; the feeder waits
for it before its first band). This board stages no `device_diag` and so has no
PUMP line: `comp.snap_stats()` climbs 1:1 with `fold_count`, and the dev
channel's `state` carries both, as its `pump` and `fold` fields.
The before/after is in #66. Measured ladder
on this glass (Star Catcher / Sakura Lua): 80MHz bring-up 24/21 -> 120MHz
MSPI 30/27 -> fold 35/30 -> game window 42/34 -> **core-0 feeder 53/43fps**.

**The feed left the VM core** (2026-08-19, the ledger's recorded strategic
lever, landed the same evening as the window): MicroPython's task is pinned
to core 1 on this port, so the band feed -- the rotate/fold synthesis plus
the queueing, ~7-8ms/frame -- used to bill every frame AND starve whenever
the VM sat inside a long native call (a moycore tick pumps nothing; the
flush wall measured 12.4ms against a 7.7ms game-window transfer). `moy_axs`
now runs the WHOLE flush on a FreeRTOS task pinned to core 0 (the CORE-0
FEEDER block in the C carries the handoff protocol), woken per band by the
SPI done-ISR, itself pinned to core 0. The 2ms soft pump timer and the
DeviceCanvas draw-op pump pokes are retired on this board (`moy_axs.pump`
survives as a no-op). The T-Deck took the same design on 2026-08-21
(`d9aa73e`) and the two feeders were merged into `native/moy_flush` the same
day, so "this board feeds off the VM core and the T-Deck does not" is history.
Measured on this glass: MP-side flush block 0ms, SPI starvation
0us (was ~4ms), flush wall 9.4ms, 0 timeouts / 0 tx errors over a
5,000-flush soak, `fold_test` re-proven at 0 mismatched bytes, on-glass
suite 10/10. The remaining gap to the T-Deck's 60/50 is now the VM core's
own frame (cart logic+render + the composite snapshot); recorded next
levers: per-cart render diets and the launcher first-paint diet (the
gesture-transition spike, which the feeder does not touch).


`native/moy_axs` -- raw `spi_master`, NOT esp_lcd, because the AXS15231B's
QSPI protocol wants the whole frame under ONE CS assertion behind a 4-byte
1-line opcode header (`0x32 00 2C 00`), which is the opposite of esp_lcd's
per-call CS cycling. That is the TRANSPORT, and since
2026-08-21 it is all this module still owns. Everything under it -- the flush
concurrency this file used to carry as its own copy of moy_lcd's design -- is
**`native/moy_flush`**, one shared body with the T-Deck, promoted the day that
board moved onto THIS board's core-0 feeder and the two halves became literal
copies of one another. Read `moy_flush.h`; it is the authority, and nothing
about the feeder or the handoff is restated here. What moy_axs supplies is
three hooks: `frame_begin` (acquire the bus, arm the window, ship the pixel
header), `queue_band` (the straight copy, the ROTATE-gather of a landscape console, or the fold synthesis into the slot
the engine hands it, queued with `SPI_TRANS_CS_KEEP_ACTIVE` on all but the
last) and `frame_end` (wait the queued bands out, close CS if the frame's
last band never went, release the bus -- THE FAILURE PATHS in the C, #205).
Bands are 32 physical rows; completion is counted by this module's `post_cb`
ISR, whose body is the engine's `moy_flush_band_done_from_isr` -- static
inline, so the callback keeps its IRAM placement. The device runs
`SPI_DEVICE_NO_RETURN_RESULT`: a band's queue slot frees as the ISR starts
it and no result is ever filed, so a band that completes late cannot leave
anything behind. The compositor over it is the kernel's
`moy_glass.BandedCompositor` (`native/moy_glass/moy_present.h`, sprint 3's
glass pass), the frame state machine in C over this module's transport entries
(`moy_axs_kwait`/`kkick`/`kship`, named through `MOY_KERNEL_PANEL`); the
T-Deck runs the same one over `moy_lcd`. The `*_fold` verbs are this module's
and the compositor forwards them; what is this board's alone is the game
WINDOW, and there is no `sd_bracket` here, because nothing else is known to
share this QSPI host. Init sequence provenance: ESPHome's AXS15231 model plus
its generated DCS tail -- the exact sequence the owner's ESPHome build runs on
this exact glass.

## Build / flash / monitor

```bash
make firmware-build-guition-s3
make firmware-flash-guition-s3 PORT=/dev/ttyACM1
make firmware-monitor-guition-s3 PORT=/dev/ttyACM1
```

The patch ladder is `build.sh`'s, each shared patch called or declined in
writing. Internal SRAM is this board's squeeze, so the network stack's static
data stays where ESP-IDF puts it except mDNS's scratch and its task's
stack, which `moybyte_patch_mdns_psram` puts in PSRAM, held only while the
responder runs (`.claude/rules/boards.md` has why the IDF-wide external-.bss
option was declined).

Bring-up smokes: `modules/moybyte_shell.py`'s `MODE` ("panel" / "touch" /
"desktop"), all self-terminating, all re-runnable from the live REPL:

```python
import moybyte_shell as s; s.MODE = "touch"; s.main()
```

## The serial dev channel

One vocabulary, every board (`runtime/boot/dev_channel.py`; the T-Deck's README
carries the RX story and the `recv` cart push, which are this board's too --
same S3 USB-Serial/JTAG, same ISR, same **16384** `[serial] window`). What is
board-specific here is where a pushed cart lands: `python tools/push_cart.py
<cart.moy> --board guition_s3` copies a folder onto whichever store the console
reports (`ws.carts_root` -- the TF card when one is in the slot, the internal
VFS when not).

**A Bench that reads every compute phase 1.4-1.7x slow after a measurement
session is a board STATE, not the image.** On 2026-09-23 two Bench runs on a
freshly flashed image read logic 26 → 38 ms and `pix` 6.8 → 13 µs while Brick
Siege and a `py` loop read normal; `moy_prof` put the time in the fold snapshot
wait and `time.sleep_ms` spinning on the system timer, and a hard reset
(`tools/board.py guition_s3 reboot`) restored the previous day's floors on the
same image. It recurred the same day after a second profiler pass. Reset and
re-run before believing a Bench regression here, and read the counter FIRST
while it is still slow: `py __import__('moy_axs').snap_stats()` is `(snaps,
snaps_sync, timeouts, wait_us)`. The suspect is `native/moy_flush/moy_fold.c`'s
snap-dead fence — one snapshot copy that times out retires the DMA engine for
the session, and every later snapshot is a CPU memcpy — which would read as
`timeouts` > 0 with `snaps_sync` climbing per frame (a clean session reads both
0 after a whole Bench). It has not been read in the slow state yet, so it is a
lead, not a finding (`docs/perf_native_gap_v1.md` §6).

## Bring-up log

* 2026-09-05 -- **the flush's failure paths are proven, not assumed** (#205;
  numbers in the issue). Three decisions, each verified on this glass with
  `moy_axs.fault(kind)` arming one failure for the next flush:
  * a band's `spi_master` queue slot frees when the ISR starts it
    (`SPI_DEVICE_NO_RETURN_RESULT`) -- the old count-based retrieve left every
    late-completing band's result filed in the driver for the rest of the
    boot (measured before the change: the driver's result queue filled to its
    depth over a run of injected late frames, and `spi_bus_remove_device`
    refuses a device in that state). Teardown/re-add DECLINED: the driver
    cannot remove a device with an unfinished transaction, so it cannot drop
    an orphan, only be blocked by one.
  * every error exit that left CS asserted now closes it (one DCS NOP header
    with no `KEEP_ACTIVE`, after the queued bands are waited out), so the
    frame after a failed one arms its window with CS high and is clean.
  * a drain that gives up is no longer followed by a kick, a bus command or
    a fold/bezel write: `moy_axs: feeder busy` is raised instead.
  * the two A/Bs the issue named were RUN and both DECLINED on data (numbers
    in #205): `-O3` on the rotate/fold gathers made the feeder's per-frame CPU
    WORSE on every cart, with the transport never starved either way; and
    `vTaskDelay(1)` in place of the fold fence's 20us spin -- the fence never
    spins on the shipped cadence, and a 10ms tick (FREERTOS_HZ 100) is the
    wrong unit for a sub-millisecond wait when it does.
* 2026-08-20 -- **stage 4 lands: the TF card is the cart store** (owner call
  "already has an SD inside, so you can do that now"; the exit-gesture DECLINE
  and the #202 close are the same session -- see the hardware table's SD row
  for the slot-numbering trap that cost the evening's plumbing). 34 carts
  seed to the card on first boot (`/sd/carts` then, `/sd/moybyte/carts` since
  2026-10-05), on-glass suite 10/10 running carts from the card, no card = the
  internal store this board shipped with.
  Also decided: **no touch-only game-exit gesture -- DECLINED** (owner: "we
  don't support that"; a paired BLE keyboard's GUI key, the pause menu's Quit, is the
  exit path on this board), and **audio stays untracked** (the board HAS an audio
  out -- a 2-pin JST1.25 speaker connector, I2S per the field guides -- amp
  pins unverified; revisit if a speaker ever gets plugged in).
* 2026-08-19 (evening) -- **the owner calls the board PORTED.** Also the
  wedge arc's closing field data: **the cable-flash replug rule is RETIRED**
  (owner observation, after many flashes since bring-up: touch answered
  immediately after every one -- the single dead-touch episode never
  recurred, consistent with the boot-race + idle-filler story in the AXS
  driver's header, `native/moy_input/moy_touchdev.c`). Flash normally; a dead touch after boot
  would be a boot-race recurrence worth a serial trace, not routine. (The
  rule lives on only in this issue thread's OLDER comments -- an agent
  following #202 chronologically re-instructed replugs twice on 2026-08-19;
  the driver docstring is the authority.) Two closers the same session:
  * **font_scale 2 was BUILT, SHIPPED AND REVERTED the same day** (the full
    A/B ran on glass with the owner's eyes on both ends). At 1x the glass was
    untappable ("impossible to tap anything"), so 2x shipped -- the #39
    layouts held at 480x320@2 (240x160 font units, narrower than the 320x240
    base, a combination no tier had run; host demo tour + on-glass 10/10) --
    and the owner's verdict on the result was "2x looks bad": text at 1x
    reads FINE here, the real problem is TAP TARGETS. The direction that
    replaces it (recorded in #202, deferred until after the UI refactor):
    interactive chrome -- bar icons especially, and menu/settings rows --
    wants a MINIMUM PHYSICAL SIZE (a PPI floor) independent of the font
    scale, i.e. a chrome_scale beside font_scale in chrome.Layout. On this
    glass 16px is 2.46mm (~165 PPI); the Library shelf already models the
    answer (resolution-driven with fs floors, the 2026-07-12 owner call).
    FONT_SCALE stays 1; do not re-flip it to solve tap size.
  * **the Bench twins ran on this board for the first time** (over the dev
    channel, feeder image; JSON via tools/p4_cart_bench.py --board guition_s3).
    The floors MATCH THE T-DECK REFEREE: idle 62.5fps p50=16ms, silent/sound
    scenes 55.5fps p50=18ms, sound ≡ silent -- despite the rotate and the
    2x-class glass, which is the fold + game window + core-0 feeder chain
    doing its job. Lua logic 2.2x Python (45.4 vs 32.2fps), draw paths equal
    within the clock -- the #66 twin-audit result reproduced. Numbers in
    #202; cross-session diffs need a fresh-boot same-shape session (the
    ledger's rule).
* 2026-08-18 -- port authored (stage 0 skeleton through stage 6 code):
  moy_axs + its compositor + axs_touch + run_desktop; `make test` green with
  the board in the staging-closure/board-toml suites.
* 2026-08-19 (the morning after, owner's eyes on the glass) -- three hardware
  verdicts and the LANDSCAPE flip:
  * **the panel discards writes until CASET/RASET are armed** -- first light's
    "coloured static" was power-on GRAM noise under a fully-successful flush;
    arming the window live fixed it, and moy_axs arms it every kick now.
  * **MADCTL MV is dead**: 0x60 and 0x20 both scramble the write path while
    0x00 stays clean. Landscape therefore rotates in the band copy
    (rotate-gather: sequential PSRAM reads, scattered writes into the
    uncached SRAM bounce -- same read traffic as the memcpy it replaced), with
    `moy_axs.set_rot(0|1)` as the direction knob; rot 0 confirmed upright.
  * **touch has two failure modes that present identically**: a SECOND
    machine.I2C(0) instance
    reads constant bytes while the driver's first instance works -- so never
    diagnose touch with a side probe, go through the live console -- and a
    BOOT RACE where the constructor's single probe read loses and
    `available` latches False for the session (the episode that looked like
    a hardware wedge until two power cycles cleared it). The ctor retries
    now, poll() re-probes every ~2s, and a constant-byte streak is named on
    serial after ~5s instead of reading as "nobody is touching the screen".
  * touch mapping CALIBRATED on glass (SWAP_XY + FLIP_X, rot 0): taps land
    under the finger, corners included.
  * the board's on-glass suite re-passed **10/10** on the landscape
    console (viewport seam now `(80, 40, 1)`).
  * **kinetic-scroll hiccup, measured and named** (open perf item, #202/#66
    style): a fling feels like start-stop-continue because the first
    repaint at a gesture transition bills ~80-84ms (frame-timer trace: idle
    frames cost 0 under the redraw gate, steady drag frames 27ms, fling
    shift frames ~0ms at 60fps -- and NO gc, the heap never jumps). It is
    the #113 retained-ring's full-paints-before-shift-eligibility cost at
    480x320. The lever is the launcher first-paint diet, not the driver.
  * lived pain: entering a game with no way out (the touch-only exit
    gesture, already on #202) -- the owner had to power cycle to leave a
    cart. Rising priority (a paired BLE keyboard's GUI key and the pause
    menu's Quit now also serve).
  * **the scroll feel, closed the same evening** (owner verdict: "perfect,
    looks better than tdeck"): the drag-hang-then-phantom-fling was the
    driver waiting the GT911's 400ms no-news bound to believe a lift on a
    controller whose only silence IS the lift. Fixed in the AXS driver
    with measured constants: a 90ms per-controller bound (2x the worst
    touched gap) plus hold-window EXTRAPOLATION (the pointer glides on its
    measured velocity through the <=90ms release window instead of
    freezing -- pixels, not physics: extrapolated frames stay stale for
    the velocity EMA). A shared-console "still finger" decay rule was
    built on the wrong model the same day and REVERTED on data -- the
    trace that killed it (a resting finger streams 88% fresh) is in the
    console.py docstring. GPIO3 is CONFIRMED the touch INT (pulses while
    touched, silent after lift) -- the recorded next lever if release
    latency ever needs to drop below ~90ms.
* 2026-08-18 (first night, on glass, first build) -- **the console runs**:
  * stage 1: `moy_axs` first light on the first attempt -- init accepted,
    banded bounce flush at **19.4ms/frame** (51.6fps ceiling; pump 5.4ms CPU,
    idle 1.1ms, blocked only 1.1ms -- the kick/pump/drain overlap works,
    0 timeouts / 0 queue errors over the session).
  * stage 2 (half): the AXS15231 touch controller answers at 0x3B and
    reports no-touch correctly. The MAPPING knobs were the ESPHome-derived
    guess that night; `guition_smoke.touch()` with a finger settled them the
    next day, and `mpconfigboard.h`'s `MOY_INPUT_TOUCH_*` carry the winners
    (see above).
  * stage 6: boots to the desktop with the seed carts on the first boot, OTA
    confirm fired (`marked app valid (slot ota_0)`), and
    **the board's on-glass suite passed** -- state shape, the
    320x480-system/320x240-game viewport seam `(0, 120, 1)`, swipes through
    the real pointer feed, a Python cart (Star Catcher) and a Lua cart (Sakura
    Lua via moycore) both run and exit, idle blank + wake, mem. Per-cart fps
    is #66's. `MODE = "desktop"` is the shipped default.
  * One anomaly on file: a single
    `frame error: 'NoneType' object isn't iterable` fired once, on the
    first-ever cart exit of the first seeded session, and never reproduced
    (not on later exits, not on a fresh boot); `_frame_error` now prints the
    full traceback so a recurrence names its line.
  * open stages/decisions: audio (stage 5 -- amp/pins unverified), and a
    **touch-only exit gesture for fullscreen games** -- this board has no
    console key of its own, so a running game with no keyboard paired has no
    on-glass exit path (tools/apps keep the bar's back; games hide the bar).
    #202 carries
    it.
