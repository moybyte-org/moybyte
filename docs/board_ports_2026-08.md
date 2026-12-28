# Board ports: the N-board architecture (2026-08)

The standing direction doc for adding boards, written the week the fork died
and the two-board build system collapsed into one strategy (#161 closed
2026-08-17). **A port reaches console-on-glass in one session** — measured on the
Guition S3, 2026-08-18, its on-glass suite passing 10/10 that night with both cart
runtimes. The bill is the table below.

Status lives in the port kit's issue (#202), not here. What IS here: the
per-board bill, the phases, and the declines. How to port a board, step by
step, is `docs/board_port_guide.md`.

## Candidates

The shipped boards are the roster in `README.md`, and no candidate is open:
the two this section argued for were ported, the Guition JC8012P4A1C on
2026-09-06 and the M5Stack CoreS3 SE on 2026-11-26 (`2b5eba574`), each
board's README the authority on what it taught. The Guition P4's entry
carried one architectural call that stands for the next desktop board:
the P4's DSI scans its framebuffer continuously, so there is no per-frame
flush to fold a rotation into, and landscape on portrait-native glass costs
a whole-frame PPA rotate per painted frame (the kernel's
`moy_glass.RotatedCompositor`, which that board pays for). **A
landscape-native panel is a hard requirement for any shipping desktop
board**; almost the whole cheap 8"/10.1" MIPI catalogue is portrait tablet
glass.

## What a port costs today (re-stated 2026-12-16)

| piece | cost | state |
|---|---|---|
| `boards/<B>/` (sdkconfig, cmake, partitions) | per-chip facts + learned prose | irreducible, and good — this is where constraints live |
| `board.toml` (modules + native, denials with whys, flash and serial facts, the profile, the hardware rows) | copy + edit | solved (#161) |
| `build.sh` | ~40 lib calls + the board's patch ladder | solved (`tools/esp32_build_lib.sh`), built in the board image (`tools/ci_image/board.sh`) |
| panel backend (native C) | 800+ lines | **the one big irreducible** — unless the panel repeats, and it does more often than expected: a 320×240 SPI panel is `moy_lcd` with a panel define (the ST7789 and the ILI9342C), and the band engine is `native/moy_flush` on every pushing panel |
| input drivers | one copy each | `native/moy_input` (the touch controllers, the T-Deck keyboard, the Gamepad3 and Keyboard3 and the trackball, selected by a board's `MOY_INPUT_*` defines) |
| a board's own chips | a board module | the CoreS3's power chip and IO expander are `native/moy_cores3` in its own tree, behind `moy_lcd`'s board hooks |
| `modules/moy_runtime.py` | board hardware + hooks: its panel, its input and the compositor it constructs | the invariant order is the kernel's (`native/moy_kernel/moy_loop.c`, #224), and every console board hands its console to it |
| `boot.py` / `main.py` / `moybyte_shell.py` | near-twins | main.py returns; the kernel runs the loop |
| Makefile targets | three a board: build, flash, monitor | `[flash]`/`[monitor]` in board.toml |
| host tables (the publisher's lists, the one-slot boards, the gc mark stack…) | one row per board | deliberate tripwires — keep; the guide's step 18 lists them |
| on-glass suite | none: one suite, `tests/glass` | the board's capabilities, read from its board.toml, choose its checks; its own hardware is one module |

## The phases

**Phase A — plumbing as data.** `[flash]`/`[monitor]` sections in `board.toml`
(chip, image offset, baud, otadata offset/size, the reset strategy) and
`[serial]` (the line state at open), read by every tool that flashes or
drives a board; each board's Makefile targets are three lines over them.
Every board's image builds here, in the board image, as preflight's
firmware lane (`tools/board.py pass --all --build-only`); GitHub Actions
builds none. Both Guitions flash like their siblings (S3 at 0x0, P4 at
0x2000), so this paid twice on arrival. `tests/test_board_toml.py` holds
the data.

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

**Phase D — the port guide, then its tool.** A walk came first: three data
points before any generator. Drafted from the
T-Deck mainline port (the most recent board to walk every stage,
2026-08-16), validated by the first Guition port and corrected by the
Guition P4 (2026-09-06), it is now `docs/board_port_guide.md`, a numbered
walk from an empty folder to a green board pass with the CoreS3 as its
worked example, and the list of shared bodies a port takes is its last
section. Two lessons from the walks it carries forward: a variant of an
existing board starts by MOVING what the two share into a shared tree, not
by copying it (the Guition P4 spent its first stage promoting the
Waveshare's silicon modules, Phase C above, and then wrote about 250 lines
of its own); and a headless board is a tier whose module set is an
allowlist, with the browser as its glass (the Zero, whose checks are
`tests/glass/test_web.py`).

The scaffold generator was declined until three ports had walked the
checklist, since before then it would be a guess about what varies. Eight
boards have walked it, and the owner reversed that decline on 2026-12-16:
`tools/new_board.py` asks about the hardware, copies the nearest shipped
board, and edits only what the answers decide (the guide's steps 1 to 5).
It writes no sdkconfig. The fragment is the twin's, prose and all, so the
codegen decline below stands.

## What the Guition S3 specifically stresses (and the P4 doesn't)

* **Input without a keyboard.** The input table and the T-Deck keyboard are
  separate (`native/moy_input`: the table in `moy_input.c`, the keyboard in
  `moy_kbd.c`), so a touch-only board takes the table and names no keyboard.
* **A third system resolution on the fullscreen tier.** 480×320 landscape
  (owner call 2026-08-18, off the portrait-native 320×480 glass), the glass's
  own 320×480 portrait the default since 2026-12 (the game in its top half,
  the touch pad under it) and landscape Settings' Screen: system UI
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
* Everything here assumes ESP-IDF. `esp32_build_lib.sh` is IDF-specific by
  name and on purpose; a non-Espressif board would be a second lib, and none
  is planned.
