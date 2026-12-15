# Board ports: the N-board architecture (2026-08)

The standing direction doc for adding boards, written the week the fork died
and the two-board build system collapsed into one strategy (#161 closed
2026-08-17). **A port reaches console-on-glass in one session** — measured on the
Guition S3, 2026-08-18, its on-glass suite passing 10/10 that night with both cart
runtimes. The bill is the table below.

Status lives in the tracker issue (see below), not here. What IS here: the
lineup, the measured per-board bill, the phases, and the declines.

## Candidates, and why

The shipped boards are the roster in `README.md`. This table is what is NOT
ported and the argument for porting it; what a shipped board taught is in its
own board-dir README and in the sections below.

| board | class | why |
|---|---|---|
| **M5Stack CoreS3** | handheld tier, 320×240 | the 320×240 player-tier candidate (#213). The M5Stack Core2 port (#222) was shelved on 2026-11-01 as too slow; its branch `core2` is parked as the base for the CoreS3 port. |
| **Guition JC8012P4A1C (P4 + C6)** | desktop tier, 10.1" | **PORTED 2026-09-06** (`firmware/guition_jc8012p4a1c/`, its README is the authority; it runs the one on-glass suite, `tests/glass`). The entry below was written before the port and its architectural call held: the glass IS portrait-native (JD9365 + GSL3680, as predicted), the P4's DSI scans continuously, and the console first ran PORTRAIT at 800×1280; the owner then chose LANDSCAPE the same morning, and the bill this row priced was paid as designed: the kernel's C `moy_glass.RotatedCompositor` paints a persistent landscape buffer and the PPA rotates it onto the glass — the whole frame per chrome paint, one rect per quiet game frame, with per-buffer stale-rect bookkeeping (the README carries the measured costs). What the port CHANGED in the tree is the point: the P4-silicon modules became the shared `native/p4/` tier (a second `[native.<name>]` source in board.toml), the DSI compositors went to the kernel (`native/moy_glass/`) and the PPA system canvas to `device/p4_canvas.py`, and the board authors no C. Two risks named below resolved at bring-up: the C6 IS ESP-Hosted over SDIO on the Waveshare's exact pins (BLE scanning on the first boot, WiFi see the README), and the schematic exists (Guition's demo zip, `5-Schematic/`). Original entry: the format test for a larger desktop tier. Same architecture class as the shipped P4 port — P4 + C6-over-SDIO + MIPI-DSI touch — so the software is a **variant port**. **The panel is the problem, and it is architectural.** This glass is 800×1280, **portrait-native** (JD9365 + GSL3680 Silead touch; the model number encodes the portrait resolution), and the P4's DSI **scans the framebuffer continuously** — there is no per-frame flush to fold a rotation into, which is the trick that saved the Guition S3 at 320×480. Landscape on portrait glass therefore costs either rotate-at-draw (scattered-stride writes, kills blit perf) or a full-frame PPA rotate per painted frame (~2MB, PSRAM-bandwidth-bound, 30-40ms class) — which kills the drag path and the quiet-frame model outright. **A landscape-native panel is a hard requirement for any shipping desktop board**; almost the entire cheap 8"/10.1" MIPI catalogue is portrait tablet glass, Waveshare's own P4 HMI family included. So port this board as a **size/legibility testbed**, not as a tier. |

## What a port costs today (re-stated 2026-08-29)

| piece | cost | state |
|---|---|---|
| `boards/<B>/` (sdkconfig, cmake, partitions) | per-chip facts + learned prose | irreducible, and good — this is where constraints live |
| `board.toml` (modules + native, denials with whys) | copy + edit | solved (#161) |
| `build.sh` | ~40 lib calls + the board's patch ladder | solved (`tools/esp32_build_lib.sh`) |
| panel backend (native C) | 800+ lines | **the one big irreducible** — unless the panel repeats, and it does more often than expected: a 240×320 ST7789-over-SPI board is `moy_lcd` on pin numbers, and the band engine is `native/moy_flush` on every pushing panel |
| input drivers | one copy each | `native/moy_input` (the touch controllers, the T-Deck keyboard and trackball, selected by a board's `MOY_INPUT_*` defines), `native/moy_flush`, `native/moy_glass`'s banded compositor |
| **`modules/moy_runtime.py`** | **board hardware + hooks: its panel, its input and the compositor it constructs** | the invariant order is the kernel's (`native/moy_kernel/moy_loop.c`, #224), and every console board hands its console to it |
| `boot.py` / `main.py` / `moybyte_shell.py` | near-twins (boot.py differs by one string) | main.py returns; the kernel runs the loop |
| Makefile targets | two lines, pattern rules over the board list | `[flash]`/`[monitor]` in board.toml |
| CI legs + cache keys | one include-row per board | derived from the board list |
| test tables (NATIVE/HOST_ONLY/WIRING…) | one row per board | deliberate tripwires — keep |
| on-glass suite | none: one suite, `tests/glass` | the board's capabilities, read from its board.toml, choose its checks |

## The phases

**Phase A — plumbing as data.** `[flash]`/`[monitor]` sections in `board.toml`
(chip, image offset, baud, otadata offset/size, flash mode), Makefile pattern
rules over the board list, CI matrix legs + cache keys derived from the same
list. Both Guitions flash like their siblings (S3 at 0x0 DIO, P4 at 0x2000),
so this pays twice on arrival. Safe, mechanical, testable
(`tests/test_board_toml.py` grows the same both-halves checks the staging got).

**Phase B — the frame-loop spine.** Extract the loop's INVARIANT ORDER into
shared code (a `FrameLoop` beside `frame_loop`'s `FramePump`): begin → input
sources → dev channel → idle tick (after EVERY input source — the wake-swallow
rule) → pointer → present hooks → `ws.frame` → tail → pace. Boards supply
`poll_input()` / `present()` / `tail()` hooks and keep their hardware.

This REVISITS a #161 decline, deliberately. "The frame loop's middle, where
the hardware genuinely differs" was true when written; the 2026-08-17
dev-channel + IdleBlank unification then deleted a third of both middles, and
what remains per-board is an enumerable hook set. And the risk that made the
decline right — no way to verify a migration on the T-Deck — is gone: both
boards carry on-glass suites now, and they are the migration gate (**both
suites green on flashed hardware, or the extraction reverts**). The order
itself is the payload: #56 (SD-before-display), the idle-after-inputs rule and
present-before-sync_back are all order bugs, and order that lives in one
shared file is order a new board cannot re-discover on glass. PURR's F13 —
quoted in #161 — is the same lesson from a 12-board OS.

Without Phase B the Guition P4's `moy_runtime.py` is a ~95% copy of the
Waveshare's 460 lines — a twin factory opened the same month the last twins
were closed.

**Phase C — drivers promoted on demand, never ahead of a second consumer.**
The rule: a driver moves from a board tree to the shared `device/` (Python) or
`native/` (C) the day a SECOND board carries the hardware, parameterized by
`board.toml` data — and not one day earlier.
  * **Touch (2026-10-07)**: every controller is the kernel's
    (`native/moy_input/moy_touchdev.c`: the GT911, the GSL3680, the AXS15231)
    over one mapping and no-news body (`moy_touch.c`); a board names its
    controller and knobs in its board profile (board.toml `[profile.touch]`,
    read at boot through `native/moy_kernel/moy_board.h`) and its pins in the
    `i2c0` row.
  * **The P4 silicon (2026-09-06, the Guition P4 as second consumer)**: four C
    modules (`moy_dsi` parameterized by a `MOY_DSI_PANEL_*` board define,
    `moy_ppa`, `moy_ble_hid`, `moy_c6`; the BLE central has since moved into
    `native/moy_input`) moved to **`native/p4/`**, declared by
    a P4 board as a SECOND native source (`[native.p4]`) rather than denied by
    every S3 board — `native/p4/` carries no `micropython.cmake` of its own,
    so the shared scan never sees it. Two Python halves followed:
    the compositor (shared Python then; the kernel's `native/moy_glass`
    since sprint 3's glass pass),
    `device/p4_canvas.py` (the PPA system canvas + the PPA smoke) and
    `device/p4_desktop.py` (the P4 tier over the shared boot spine
    `device/desktop_spine.py`, which all four console boards take since
    2026-09-16 -- the boot order, the service set and the frame loop; a board
    passes its name, compositor, inputs, store and constants and takes the
    rest. The 2026-09-09 P4 promotion found the two boards' `run_desktop`s
    differing in fifty lines of which all but five were a print string).
    The P4
    silicon patch became `patches/p4_*.patch` behind a shared build-lib
    function. What stayed per board: the backlight (GPIO + polarity), the
    touch driver, the canvas sizes, `run_desktop`.
  * **GSL3680**: the firmware blob is the BOARD's (`gsl_fw_jc8012.c` beside
    its `mpconfigboard.h`): it carries one glass's sensor geometry.
  * **The QSPI panel**: `moy_lcd`'s VALUE is not the ST7789 init table — it is
    the band/bounce/kick-pump-drain machinery and the hard-won DMA rules
    compiled into it. Whether the AXS15231B backend shares that C core
    (parameterized io layer + init table) or stands alone was a bring-up
    decision to make ON HARDWARE, not in this doc. **ANSWERED 2026-08-18: it
    STANDS ALONE** — `native/moy_axs`, raw `spi_master`, because the whole
    frame ships under ONE CS assertion and no io-layer parameter over
    `moy_lcd`'s body expresses that. The DESIGN crossed verbatim (bands, the
    two internal-SRAM bounce slots, kick/pump/drain, DMA only from internal
    SRAM) and the code did not — which is the shape Phase C's rule wants, and
    the reason the copy is cheap to keep honest.

    **AMENDED 2026-08-21: the answer split in two, and half of it flipped.**
    The TRANSPORT verdict stands unchanged and is not re-litigated — one CS
    for the whole frame is still not an io-layer parameter over esp_lcd's
    per-call CS cycling. But the day the T-Deck's flush moved onto the
    Guition's core-0 feeder (`d9aa73e`), the "design crossed verbatim, code did
    not" half stopped being true: the feeder, the two-slot pacing, the
    semaphore handoff and its documented races, the reset-order invariant and
    the PUMP meters became LITERAL copies — `modmoy_lcd.c` said so in its own
    comments ("handoff protocol, copied from moy_axs verbatim"). A protocol
    with documented races that lives twice is a protocol whose next fix lands
    once, so that half is now **`native/moy_flush`**: a shared support library
    (registers no MicroPython module) that owns the frame state machine, the
    feeder, the bounce slots and the meters, with each panel module supplying
    three transport hooks (`frame_begin` / `queue_band(slot, src, k, y, rows,
    last)` / `frame_end(ok)`). It rides `[native.shared]` like any other C
    module; the P4 denies it, because DPI scans PSRAM continuously and has no
    bands to feed. Measured on glass the same day: T-Deck 59.0 → 58.9 fps and
    the Guition 44.7 → 45.1 (Brick Siege, fresh boot, both inside noise),
    `idle=0 gaps=0 timeouts=0 errs=0` on both, and the Guition's `fold_test`
    still 0 differing bytes. Note which way the promotion ran: the SECOND
    consumer is what made it shareable, exactly as Phase C's rule says — the
    trigger was not a third board but the two boards CONVERGING.

  * **The panel compositor**: promoted the same day and for the same reason
    (#206 item 1) as a shared Python body, and since sprint 3's glass pass
    (2026-10-07) the kernel's `moy_glass.BandedCompositor`, its frame state
    machine in C (`native/moy_glass/moy_present.h`). It owns the backend
    contract, the drain-swap-kick overlap, the ping-pong and the meters; each
    board passes its native module in and keeps only what is its own --
    geometry, the `async_flush` revert flag, the T-Deck's `layer_copy_async`,
    each panel's game window over its own geometry -- and the fold and SD-guard verbs are the panel
    module's, which the compositor forwards only where the module has them: a
    board without the lever carries no such attribute at all, which is how a
    board says it lacks one. The fold went shared with no frame-rate cost on
    either board (#66 holds the measurement).

**Phase D — the port checklist** (below). A checklist, not a generator —
three data points before any codegen. Drafted from the T-Deck mainline port
(the most recent board to walk all six stages, 2026-08-16) after Phases A–C
landed; the first Guition port validated it, and the Guition P4 (2026-09-06,
the third walk) corrected it in two places, both recorded at stage 0.

## The port checklist (Phase D)

Every stage is a **flashable bisect point**: consecutive images differ by the
thing under test. Every bring-up program before stage 6 is **self-terminating**
(paints, prints a number, returns to the REPL — never spends a REPL the owner
might still have had).

**Stage 0 — the skeleton.** `firmware/<board>/` with: `board.toml` (start from
the sibling of your tier; write `[board]` chip/ota/tier + tier_why, `[flash]`
`[monitor]`, the `[modules]`/`[native]` denials WITH reasons — the whole
console stages from here on, deliberately: images must differ by the subsystem
under test, not by a megabyte of frozen bytecode), `boards/<BOARD>/`
(mpconfigboard.cmake/.h, `sdkconfig.board` with the prose beside every value,
the OTA-shaped partitions CSV), `build.sh` (source
`tools/esp32_build_lib.sh`; write only the board's patch ladder + sdkconfig
guard list), a `native/micropython.cmake` including the board modules +
`.staged/micropython.cmake`, and `modules/` with `boot.py`/`main.py`/
`moybyte_shell.py` (MODE string, self-terminating smokes) + `moy_runtime.py`
(run_desktop). The board's hardware VALUES are its profile, never a define:
every pin in a `[hardware]` row, and what a driver reads beside its pins (the
kernel's bus clock, the SPI panel's write clock, a card's LDO, the speaker's
controller, rate and codec, the touch controller) in a `[profile]` table,
generated into the image and read at boot through one reader
(`native/moy_kernel/moy_board.h`; `tests/test_board_profile.py` holds each
board's profile complete for what it takes). The constants its runtime
reads (its id, its glass's diagonal and rotation, its canvas's measured costs,
its gauge) are board.toml's too, staged beside its modules as
`board_values.py` (`tools/board_config.py`'s `board_values`), which
`moy_runtime.py` imports and never restates. `mpconfigboard.h` carries what
decides which C is compiled in. Add the Makefile build target and the CI
matrix row. Run
`make test`: the staging-closure/board-toml suites must pass before any
hardware exists. **`git add` the board-authored modules BEFORE the first
build** (Guition P4, 2026-09-06): the stager prunes every untracked `.py` in
`modules/` it did not stage, so an unadded `moy_runtime.py` is deleted by the
build and the image freezes without it — a board that boots to a bare REPL
and looks like a dead port. The same git-tracking is what every
"every board …" host test reads, so an unadded tree also fails those with
`FileNotFoundError` rather than with a message about the board. **A variant
of an existing board starts by moving, not copying**: the Guition P4 spent
its stage 0 promoting the Waveshare's silicon-level modules to shared trees
(Phase C above) and then wrote ~250 lines of its own.

**Stages 1-6 are SKIPPABLE, all of them, and one board skips all of them.**
The Zero (`firmware/seeed_xiao_esp32s3_zero/`, promoted to a build target
2026-08-29) has no panel, no touch, no input device, no card slot, no audio and
no frame loop: the browser runs the console and the board is its cart store. So
the port was stage 0 and stopped. Two things that walk out of it and apply to
the next one:

* **A tier decides the module set, and "headless" is a tier.** That board's
  `[modules.shared]` is an ALLOWLIST — the first — because `runtime/` is the
  console and the default answer on a board with no console is no, not yes. The
  shape is declared in `board.toml` and pinned in both directions; the reasoning
  is in that file and in `tools/board_config.shared_strategy`.
* **Stage 6's exit criteria assume glass and do not generalise.** "The desktop
  on glass" and "the board's on-glass suite passes" have no headless meaning;
  what replaced them there is the board answering its own endpoints over the
  network. A future headless port should say what its equivalent is rather than
  quietly dropping the criterion.

**Stage 1 — panel.** The board's compositor (implementing
`docs/surface_model_v1.md` §4 — size/framebuffer/gfx/flush/sync) over its
native panel module. A board that PUSHES frames writes neither half from
scratch: **build the kernel's `moy_glass.BandedCompositor`** over a native
module exporting the `init`/`fb`/`nfbs`/`kick`/`drain`/`show`/`stats`/
`pump_stats`/`backlight` verb set and the kernel entries `kwait`/`kkick`/
`kship`/`kbacklight` (named by `MOY_KERNEL_PANEL`, with `MOY_GLASS_BANDED` in
`mpconfigboard.h`), which is `native/moy_flush` plus three transport hooks. If
the board grows a second copy of the ping-pong or the meters, something is
being re-discovered. Smoke: colour bars + checker, printed flush µs. The
MADCTL / byte-order / rotation table in the T-Deck README's stage-1 section is
the debug map. Decide the panel driver's share-or-stand-alone question ON THIS
GLASS (moy_lcd's band/bounce machinery vs. a new io layer) — and note the
question is now narrower than it was: a board that PUSHES frames should TAKE
`native/moy_flush` (the feeder, the bounce slots, the handoff, the meters) and
write only its three transport hooks, so "stands alone" means the transport,
not the concurrency. A board whose panel scans continuously (DPI) denies
moy_flush in `board.toml` and has no stage-1 flush at all.

**Stage 2 — touch.** Name the controller in board.toml's `[profile.touch]`
(its kind, address and mapping; its pins on the `i2c0` row;
`native/moy_input/moy_input_task.c` reads them at boot) if the kernel drives
the part (the byte-order caveat: read the dump, never
assume); calibrate with a corner-target smoke; bake the swap/flip knobs with
the calibration date. A new part's protocol joins `moy_touchdev.c`, shared.

**Stage 3 — input beyond touch** (keyboard/trackball/BLE), if any. This is
where the poller-thread question lives on a bus-contended board.

**Stage 4 — storage.** SD or internal VFS; the store root must not shadow a
frozen module name (`/moy/carts`, never `/moybyte/...`): a console board
takes `device/desktop_spine.py`'s roots, the card's, the flash's and the OTA
directory, with its idle blank. The card's row
(`sdmmc0`, an `sd_cs` on `spi2`, or `spi3`) picks its driver in
`native/moy_sd/moy_sd.c`, and an SDMMC slot powered by an LDO names the
register in `[profile.card]`.

**Stage 5 — audio**, if wired: the moy_audio usermod taken in board.toml and
the board's I2S pins in its `speaker` row and the controller, rate and codec
in its `[profile.speaker]` (`native/moy_audio/moy_aud_out.c` lists what it
reads; the mix's layout, `MOY_AUDIO_STEREO`, stays in `mpconfigboard.h`).

**Stage 6 — the console.** run_desktop = construct compositor/canvas/inputs,
`DeviceBoot` → `console.build_console` (its services hook wires
`ws.updater`/`ws.webhost`, `device/wire_links.py`) → `DevChannel` (+ board extras via its `extra`/`env` hooks) → `Desktop.run`,
which binds the board's input hardware into the kernel's input stage and
hands the console to the kernel's loop (`native/moy_kernel/moy_loop.c`). Exit criteria, all three: the desktop on glass;
`make test` green; **the board's on-glass suite exists and passes**. To
publish, the board's `[board] ota` id goes in three lists beside its CI
matrix row: `tools/publish_firmware_release.py`'s `OTA_IMAGES` (its app
image; `NO_OTA` where its partition table has one app slot, whose manifest
the board reads and judges a cable install),
`tools/fetch_ci_firmware.py`'s `BOARDS` and `site/build.py`'s `BOARDS` (the
flasher card). `tests/test_firmware_release.py` and `tests/test_site_flash.py`
fail on a matrix row missing from any of them.

**TAKE THESE, DO NOT COPY THEM** (2026-08-28, #206 — the third port paid for
each of these by copying, and a fourth would pay again):

- **The panel compositor** is the kernel's C `moy_glass.BandedCompositor`
  (`native/moy_glass/`); a board constructs it over its own native panel module
  and passes its levers. A lever the
  board lacks is expressed by the ATTRIBUTE'S ABSENCE (`fold_supported`), never
  by a zero.
- **The PERF line** is the kernel's (`native/moy_kernel/moy_perf.c` writes
  it from the loop's account stage; `runtime/system/perf_line.py` is its field table
  and parser). A board emits the SAME field set as every other
  board and prints `-` for what it cannot measure. Do not add a board-shaped
  variant: three of them existed under one name, and the odd one out was
  silently unreadable by `tools/p4_perf.py` for as long as it existed.
- **The on-glass suite** is ONE, `tests/glass`, and a board writes no suite
  file: its board.toml's capabilities (`tools/board_caps.py BOARD`) choose
  which checks run there, each hardware row names the check that covers it
  (`check`, with the facts that check reads: a panel's canvas, an LED
  count), and a check only this board can make goes in
  `tests/glass/boards/test_<id>.py` under `check = "own"`. Its numbers (a
  cart's fps floor, the idle baseline) are `tests/glass/floors/<id>.py`, and
  `tests/glass_map.json` maps every check to where it runs.
  `tests/test_board_caps.py` fails a driven row with no check. Reset vs
  attach comes from `board.toml`'s `[serial]`, never from a choice written into
  the suite — opening a SoC-USB board with both lines low chip-resets it, and
  every read afterwards returns nothing forever, which reads exactly like a
  dead board.
- **A chip's platform mechanics** are the chip's rows of `docs/chip_divergences_2026-12.md`: a port on a chip already in the
  fleet takes them, and a new branch on the chip in `native/` is named there
  (`tests/test_chip_divergences.py`).
- **The flush engine** is `native/moy_flush`; its header is the authority, and
  `tests/moy_flush_harness/` compiles it on a host with no board attached, so a
  change to it is testable before it reaches glass.

## What the Guition S3 specifically stresses (and the P4 doesn't)

* **Input without a keyboard.** The input table and the T-Deck keyboard are
  separate (`native/moy_input`: the table in `moy_input.c`, the keyboard in
  `moy_kbd.c`), so a touch-only board takes the table and names no keyboard.
* **A third system resolution on the fullscreen tier.** 480×320 landscape
  (owner call 2026-08-18, off the portrait-native 320×480 glass): system UI
  responsive at native res (#39 — closed, the machinery exists), the game a
  fixed 320×240 composited 1:1. First fullscreen-tier board where system
  canvas ≠ game canvas — the seam the P4 runs windowed, run fullscreen.
  **It carried**: the existing `SystemCanvas` + `wm.composite_game`, zero new
  shared code, pinned on glass by the panel check its panel row names
  (`tests/glass/test_panel.py`). What did NOT carry
  is chrome legibility at this PPI — a font_scale 2 build was made and
  REVERTED same-day on owner verdict (2026-08-19); the real fix is a PPI floor
  on bar icons and menu rows, independent of font scale, deferred in #202.
* **Backlight as PWM** (GPIO1) — `set_backlight` grows a duty, or stays
  binary; owner call at bring-up. **ANSWERED 2026-08-18: binary.** Every caller
  in the console — the boot light-up fence, `IdleBlank`, the dev channel's
  `bl` — asks for on/off, so the duty stays unbuilt until something wants it.
  **Built 2026-11-02** with the OS plan's first step (the cheap fixes):
  Settings' Brightness and the idle ladder's dim rung want it, and every
  console board's light takes the kernel's level (`moy_light_ledc.h`).

## Declined (recorded so it is not re-litigated)

* **A driver registry / ABI / swappable UI backends** — PURR's own F14 is the
  bill (17 backend-macro call sites, icons silently gone on three apps).
  #161's verdict stands: take the board file, leave the ABI.
* **Full sdkconfig codegen** — `sdkconfig.board` stays the store, with the
  learned prose beside each value, exactly as the PURR board-file lesson
  wants. The decline STANDS and was re-affirmed 2026-08-21 rather than
  re-litigated: generating the fragment from `board.toml` would move 13KB of
  measured prose into TOML strings and put a generated file in the build's
  input path, for no fact that is not already in one place.
  What the entry always said should be data — "the option lists are data fed
  to the shared guard" — was NOT true in practice: each `build.sh` handed
  `moybyte_partition_and_sdkconfig_guard` a hand-typed SUBSET of its own
  fragment, and an option missing from that subset silently no-ops on a warm
  build dir (IDF only generates a build's sdkconfig when the file is absent).
  `082fb9e` exercised it live. So the guard now DERIVES its list from the
  fragment (`board_config.py sdkconfig-required`), stamps the fragment +
  `mpconfigboard.cmake` + `MPY_TAG` to decide staleness exactly, reads the
  partition-table filename out of `CONFIG_PARTITION_TABLE_CUSTOM_FILENAME`
  instead of taking it as a second argument, and reports any decided setting
  Kconfig REFUSED. One store, no copies, nothing to assert in a test — which
  is why this is a build mechanism and not a ratchet suite.
* **A board scaffold generator** — before three ports have walked the
  checklist, a generator is a guess about what varies.
* Everything here assumes ESP-IDF. `esp32_build_lib.sh` is IDF-specific by
  name and on purpose; a non-Espressif board would be a second lib, and none
  is planned.
