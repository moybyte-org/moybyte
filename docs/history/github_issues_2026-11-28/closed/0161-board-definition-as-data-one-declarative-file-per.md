# #161 — Board definition as data — one declarative file per board instead of six places

- **State:** CLOSED
- **Labels:** maturity:idea, area:tooling, area:p4, area:tdeck, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-26
- **Updated:** 2026-08-17
- **Closed:** 2026-08-17
- **URL:** https://github.com/moybyte-org/moybyte/issues/161

## Description

**Nice-to-have, not urgent** — recorded now because the cost curve is in the number of boards, and a multi-board lineup plus the XIAO Zero port are what would make it pay.

Idea borrowed from [PURR OS](https://github.com/pastorcatto/purr-os-esp32), which supports 12 boards from a single declarative file per device (`source/devices/<name>/device.pcat`).

## Today

A board's definition is spread across at least six places, in three languages:

| Where | What lives there |
|---|---|
| `boards/MOYBYTE_P4/sdkconfig.board` | PSRAM speed, flash size, partition file, DSI ISR placement, NimBLE tuning |
| `boards/MOYBYTE_P4/mpconfigboard.cmake` / `.h` | IDF target, board name, feature toggles |
| `build.sh` | staging lists, **imperative `sed` blocks** that append options into `sdkconfig.base` / `sdkconfig.spiram_oct` |
| the board's `README.md` | the hardware-learned constraints, in prose |
| `CLAUDE.md` | the same constraints again, summarised |
| the module sources | pin numbers, in code |

With two boards this is tolerable. The T-Deck half is the least comfortable part: `MOYBYTE_CACHE_GEOMETRY` and `MOYBYTE_EXTMEM_SPEED` are shell functions that mutate upstream files in place, with the reasoning in shell comments. It works, it's well-commented, and it is not a thing a third board inherits cleanly.

## What PURR does

One file per device declares the whole board — `[device]` (chip / flash / psram), `[drivers]` (display, touch, input, radio, gps, battery — **by driver name**), `[modules]`, `[apps]`, `[pins]`, and a `[flash]` section that is **init priority as data** (tier 1/2/3). A build tool turns that into static registrations and sdkconfig; nothing about the board lives in the builder.

Two details worth more than the format itself:

**1. Init order as declared data.** Their post-mortem F13 was a load-order race: settings initialised *after* the UI because of its priority tier, so every stored preference silently lost to compiled-in defaults until something rebuilt the surfaces — sleep/wake "fixed" it, which is why it was reported as an NVS bug. Our moybyte-org/moybyte#56 was the same species: SD-before-display, order-dependent, and it presented as "no-SD boots, SD-with-files doesn't." **Order that lives in a table is order you can read; order that lives in call sequence is order you rediscover on glass.**

**2. The hardware history lives at the config site.** Their `device.pcat` carries, inline next to the value it explains, the full narrative of what crashed and why the pin is what it is — e.g. `sd_cs` was 13, which collided with the real LoRa BUSY pin, corrected against LilyGo's own header. We keep that same knowledge, but in the README and CLAUDE.md, one indirection away from the line that encodes it.

## Sketch

- [ ] Decide whether this is a real generator or just consolidation. A `boards/<name>/board.toml` that `build.sh` *reads* (instead of `sed`-ing upstream files) captures most of the value at a fraction of the cost — full codegen is probably over-engineering for 3 boards.
- [ ] Fields worth moving first: PSRAM/flash speed + mode, cache geometry, CPU freq, partition table, staged module list. These are exactly the knobs moybyte-org/moybyte#159 is A/B-ing, and having them as data is what makes an A/B a one-line diff rather than a shell edit.
- [ ] Pins are the other obvious candidate but are lower value for us — we have far fewer board-specific peripherals than a 12-board OS.
- [ ] Whatever moves, the prose rationale moves **with** it. A board file with the constraints stripped out is worse than what we have now.
- [ ] Init order: worth writing down explicitly even without a generator, given moybyte-org/moybyte#56 and their F13 both being order bugs.

## Explicitly not proposed

Their driver-registry side — `driver.pcat`, `catcall_version`, the `.purr` ABI, swappable UI backends. That's the machinery for third-party drivers across 12 boards; we have two boards and one canvas contract, and their own F14 (app icons silently vanished across three apps when a device changed UI backend, because 17 call sites guarded on a backend macro) is the bill for it. Take the board file, leave the ABI.

## Comments (2)

### nikola-j — 2026-08-15

Phases 3, 4 and 5 landed on `dev` (`c52b795`, `ef03b78`), plus Phase 0a/0b and the Phase 2 web-console work earlier.

**Phase 3 — `board.toml`.** Both boards staged `runtime/*.py` by ALLOWLIST: 54 hand-written `cp` lines on the T-Deck, 65 names in two loops on the P4. `docs/backend_contract_v1.md` §8 claimed the P4 already used a denylist — it never did (`git log -S'DENY'` on that file is empty), so the real exposure was twice what the doc said, and a new shared module reached the web runner automatically and *neither* board. That is exactly how the T-Deck came to be missing the web console.

Each board now carries a `board.toml` that `build.sh` reads via `tools/board_config.py` — data, not a generator, per this issue's own sizing. `[modules.shared]` is a denylist where every `[[deny]]` names the file, a kind, and a prose `why`; the rationale moved out of build.sh comments and CLAUDE.md into the file it governs. The P4's `[modules.device]` staging deliberately stays an allowlist, with the reason recorded: `runtime/` is a shared tree whose default answer is "yes", a board's `modules/` is not.

Three things the flip exposed, which is the point of doing it:

1. **Stale modules were still being frozen.** `modules/` is gitignored and never cleaned, and the freeze takes the *directory*, not the list `build.sh` copied. `canvas.py`, `palette.py` and `moy_lua_glue.py` were still sitting there on any warm checkout — and therefore in every image built on one — long after the commits that deleted them. `c36b292`'s "~1,600 lines of flash back" was not true on any existing tree. The stager prunes untracked strays now. (The P4's flashed image does not carry them — probed on glass — so the blast radius is the T-Deck and warm rebuilds.)
2. **The ignore rules were a third and fourth copy of the staging list** — the repo root's and the T-Deck's both enumerated every staged file and both were stale in both directions.
3. The two boards' runtime sets differ by exactly `wm_windowed.py` + `surface.py`, the presentation tier — now an asserted invariant rather than a coincidence.

`test_staging_closure.frozen_set()` derives from `board.toml` now. Its `HOST_ONLY`/`NEVER_ON_A_BOARD` tables deliberately do **not**: they are tripwires that must fire when someone removes a denial, and deriving them would delete the assertion along with it. They are cross-checked against the denials in both directions instead — which immediately caught the boards' tables being four names shorter than the web's.

**Phases 4/5 — `runtime/device_boot.py`.** `DeviceBoot` + `OtaHealth` + `FramePump`, importing no board module (every hardware object is an argument), so it stages to both boards and is executed by host tests. Boards shed **172 lines**, not the ~380 the plan estimated — the 19 steps are identically ordered, but only about half those lines are shareable without flattening a real hardware difference.

Deliberately not extracted: service assignment (`ws.updater`/`ws.webhost`/`ws.reboot_hook`/`ws.wm`), because `test_board_service_parity` reads each board's `run_desktop` for `ws.<service> = …` and would go blind for ~20 lines' gain; a monolithic `boot_console(hooks…)` needing ~12 hooks; and the frame loop's middle, where the hardware genuinely differs.

**`_pace_debt` was an oversight, not a decision.** It shipped 2026-08-10 into the T-Deck's loop alone, but frameskip — the thing it corrects — has shipped on both boards since 2026-07-10, and the P4 even carries a serial `skip 0|1` to A/B it. It is pacing arithmetic, not a panel property. Nothing in the tree could have flagged the gap because each board wrote its own loop, which is this issue's thesis in one example. Now on both.

**On P4 glass** (flashed from this tree): boot sequence byte-identical, `boot.lit`/`boot.done` True, `pump.frame_ms` 16, debt 0 at rest and drained to 0 after a drag, `updater.confirmed` True, pace ladder `[16, 11, 0, 0]` exactly as predicted. Carts unmoved — Brick Siege 61/61, Brick Siege Lua 60/60, Celeste Classic 61/61. On-glass suite 22/22.

**The T-Deck ships unverified** (not connected; its USB-CDC RX is dead under the desktop). Its only observable deltas are diagnostic: `first frame in Nms` now excludes one splash flush, the `STAGE rd-entry` census may shift a few hundred bytes, and `set_backlight` is imported once rather than per call. Its pacing arithmetic is copied line-for-line.

Remaining: the Phase 2 tail (T-Deck stream_gate + WiFi-vs-LCD-DMA, needs that board), Phase 6 (optional by this issue's own ranking), a `web_runner/board.toml`, and moving `device_util`/`device_canvas`/`device_api`/`moycore_glue` out of the T-Deck tree — blocked on their `framebuf`/`moy_gfx`/`machine` imports, and recorded in the P4's `board.toml`, which had promised Phases 4/5 would move them.

### nikola-j — 2026-08-17

Closing: the remaining items landed on `dev` (2026-08-17, `647efed` + the fork-deletion week), and what's deliberately left undone is this issue's own "explicitly not proposed" territory.

**Since the 2026-08-15 comment:**

* **The device tree moved.** `device_util`/`device_canvas`/`device_api`/`moycore_glue` (and the rest of the device tier) left the T-Deck's board directory for the repo-root `device/` with the fork's deletion (`a02bb33`) — the "right end state" the P4's board.toml had promised. Both boards' `[modules.device]` sections now point at the shared tree.
* **The C-module list is data** (`647efed`). Each board.toml carries `[native.shared]`, a denylist over `native/` with a prose `why` per denial (the P4 denies `moy_sd` + `moy_audio` — the decisions its hand-written `cp` list used to encode silently); `board_config.py stage-native` stages copies and generates the cmake include list, so neither build.sh nor the tracked cmakes name a shared module. `test_staging_closure` cross-checks the hand `NATIVE` tripwire against the declaration — which immediately caught the tripwire's p4 row missing `moy_web`.
* **`web_runner/board.toml` exists** — the last hand-rolled DENY list, converted set-identical with reasons beside every exclusion; the closure test's shell-regex extractors are deleted.
* **The twin build.sh blocks became `tools/esp32_build_lib.sh`** — toolchain setup, native staging + web blob, OTA stamp, frozen manifest, sdkconfig guard, size guard. Killing the twins killed two real drifts: the OTA stamp read `FIRMWARE_VERSION` from two different paths, and the P4 generated the web blob into the *shared* `native/` tree (racing a concurrent T-Deck build).
* The **Phase 2 tail** ("T-Deck stream_gate + WiFi-vs-LCD-DMA") is moot: the streaming stack was deleted in the 2026-08 sunset, and the T-Deck's web-console wiring documents the WLAN-vs-LCD-DMA risk at the Settings row that takes it.

**Deliberately not done, per this issue's own sizing:** full sdkconfig codegen ("probably over-engineering for 3 boards" — the option lists are now data passed to the shared guard, but `sdkconfig.board` stays the store, with the hardware-learned prose beside each value exactly as the PURR lesson wanted); pins as data (lower value for us, unchanged).

Verified: full host suite green (2285), both boards built clean on the shared spine and passed their on-glass suites (T-Deck 8/8 — a suite that exists as of today, #201 — and P4 24/24).
