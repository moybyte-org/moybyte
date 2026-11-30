# #224 — Kernel in C below an app verb table: the Python VM stops being the OS

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:wm, area:player, build:device
- **Author:** nikola-j
- **Created:** 2026-09-26
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/224

## Description

## The direction

Move the C boundary up: an **app verb table**, with the OS below it in C and apps above it as guests. The cart tier already crossed this line (the cart verb table is the narrow waist, libmoy and moycore are C on every tier, and the host builds the same C through ctypes shims). This issue is the same move for the shell.

**The payoff that matters most is that the Python VM stops being the operating system.** Today MicroPython *is* the OS: the window manager, the store, the compositor state and the launcher live in its heap. That is why freeing memory for a heavy app means rebuilding the shell, and why a wasm cart like Doom (#158) competes with the launcher for PSRAM. With the kernel in C, Python becomes one app runtime next to Lua and wasm, and ending an app can tear that VM down and restart it on a clean heap while display, input, storage and window state stay up in C.

**What it buys**

- Clean memory for every app without a reboot (a restartable app VM), not just for wasm.
- Explicit lifetimes: data owned by C is freed exactly when said and never fragments the collector's heap. MicroPython's collector never moves an object, so today a few surviving shell objects pin whole heap chunks: about 4 MB of heap after boot holding well under 1 MB live.
- The S3's named remaining perf lever: `docs/moycore_direction.md` §4 says it is the chrome and internal SRAM, not the engine — exactly the code that crosses.
- One app API for Python, Lua and wasm apps.

**It fits settled decisions.** "Everything that can be moycore is moycore" (`docs/moycore_direction.md` §3). The why-not-LVGL decision (`docs/surface_model_v1.md` §8) objected to a C library that cannot run the host simulator and would fork the shell into two UIs; our own C built for the host has neither problem. "No widget tree, ever" still stands.

## What crosses, and in what order

Below the line today, in Python:

| subsystem | module | lines |
|---|---|---|
| kernel and window facade | `runtime/console.py` | 4,211 |
| device canvas | `device/device_canvas.py` | 3,175 |
| Player | `runtime/player.py` | 2,044 |
| windowed WM | `runtime/wm_windowed.py` | 1,924 |
| toolkit | `runtime/ui.py` | 1,891 |
| cart store | `runtime/moy_carts.py` | 1,691 |

The launcher, settings and every editor are apps and stay above the line. No rewrite: one crossing at a time, under the moycore rule that the trace vocabulary is extended *before* anything crosses (`tests/test_semantic_traces.py`). Ordered by payoff:

1. Data with clear lifetimes: the store's catalogue and cover cache (about 125 KB of PSRAM per cart on the card, #66).
2. The frame path: compositor, bar, window chrome.
3. Input and event routing. With 1–3 in C the app verb table exists in practice.
4. The restartable app VM.
5. The toolkit last, or never: its value is iteration speed and it holds little memory.

## Prerequisites that pay on their own

- **A heap census by owner.** We meter totals, not which subsystem owns which part of the Python heap. It picks the first crossings.
- **A release protocol.** Each memory-holding subsystem registers how to let go and how to rebuild; before an app starts, the shell releases cheapest-first until the app's declared need fits.
- **App arenas in the collector.** A third patch to MicroPython's gc: an app's allocations go into fresh heap chunks, so they empty and return to PSRAM when it exits.
- **Soft reset as the backstop.** MicroPython's soft reset already frees the whole heap and hands grown chunks back to PSRAM; our native modules (flush task, audio, panel, SD, moycore, moy_wasm) need shutdown hooks before the console can use one.

## Language: C

Decided in discussion (2026-09-26): Rust removes memory-error crashes at compile time but a panic still takes the board down, most kernel code is glue to C (MicroPython, ESP-IDF, libmoy, WAMR) and would be `unsafe` at every boundary, and the S3's Xtensa needs Espressif's forked Rust toolchain. C++ adds no memory safety. What contains crashes is architecture and tooling, none of which either repo has yet:

- Run the host builds of every C module under AddressSanitizer and UndefinedBehaviorSanitizer in CI.
- Fuzz the parsers that read untrusted bytes (manifests, store formats, images, the wasm module check).
- Keep the kernel small; complex or untrusted code runs above the line in a VM.
- A crash-only kernel: a C crash records its reason, reboots into the launcher, shows it, and reports it over the dev channel. Today it is ESP-IDF's default print-and-reboot with nothing recorded.

Revisit Rust per subsystem where one is a self-contained logic core with a narrow C interface.

## Costs

- Size: roughly 15,000 lines of Python become a larger C codebase — months, not a sprint.
- Crash semantics: a Python bug gives a traceback, a kernel bug takes the board down (see above).
- Flash: compiled C is usually larger than frozen bytecode; the P4 images have about 400 KB of headroom left and may need bigger app slots, a repartition that is cheap only while there are no users.
- A second public contract: the app verb table needs a semantic trace pin like the cart verbs so the tiers cannot drift.

## First deliverable

A direction doc, through the design-doc workflow with its adversarial reviews, before any code crosses. It reverses the "Python is the shell" arrangement, so it is settled on paper first. Doom on the floor board is the acceptance test for the memory half (#158).

## Comments (70)

### nikola-j — 2026-09-27

## Direction doc landed on dev (2026-09-27)

`docs/native_kernel_2026-09.md` (dev 9a27639) is this issue's first deliverable. Rev 2 folds the architecture (REWORK) and performance/hardware (STANDS WITH FIXES) review passes; its §12 is the finding-by-finding ledger.

What it changes against this issue's body:

- **The line.** The OS is native code below the app verb table; Python is an app runtime and stops while no Python app or cart runs, so a Lua or wasm cart gets the PSRAM the Python heap holds today. Our shipped apps stay Python; the launcher is decided by measuring exit-to-launcher time.
- **Language reopened for a spike.** The kernel is now tens of thousands of lines of logic and concurrency, not glue, so sprint 1a writes the smallest store component in Rust and in C. Rust must link into all five firmware targets, the web runner under the pinned emscripten, the host and unix builds, and pass size, unaligned-access and icache checks on the S3. If it doesn't, the kernel is C and nothing else in the plan changes. The containment listed here (sanitizers, fuzzing, crash-only kernel) applies either way.
- **The order is replaced by eight sprints:** evidence → language → store → spine (with a native recovery screen) → survival set (input, audio, glass, SD gate, frame tail, radios) → cart path (VM-free runs; the memory acceptance test) → app ABI (a redesign, import-shaped, for Python and wasm apps; no Lua apps) → toolkit → window managers.
- **Dropped:** the release protocol, app arenas and the soft-reset backstop, because the VM stop would undo each of them.
- **Corrections to the numbers here:** the OS side is about 45,000 lines of Python, not 15,000. Doom after the compiler fix is still 8–32 KB over on the Guition S3, within run-to-run noise. `_LAYER_POOL` is a named candidate for the T-Deck's retained ~200 KB.

Deferred to sprint 0 (owner): the return budget, and whether a `_LAYER_POOL` fix lands on its own if the census names it.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

## Accepted (owner, 2026-10-05) — sprint 0 started

`docs/native_kernel_2026-09.md` rev 2 is accepted (dev 61b964f). The sprints of §6 run in order; this issue holds where each one stands.

**Sprint 0 — evidence**, split into work packages:

- [ ] Meters: a `heapcaps` dev-channel word (PSRAM and internal: free, largest, low-water; the GC heap held / live / areas) and a GC-pause field in PERF
- [ ] The complete per-module placement of `runtime/` and `device/` (§2.2)
- [ ] The stop inventory (§4.4) and the embed-vs-port-fork decision
- [ ] The census by owner on both S3 boards, `_LAYER_POOL` first; Doom's fit over ≥5 boots per S3 board; launcher import + construction time
- [ ] The stop/start spike on an S3: 100 cycles with the flush task and a C-owned touch poll alive, `heap_caps` free flat
- [ ] The P4 repartition costed
- [ ] The gate: cart-available PSRAM threshold, the kernel's fixed share, per-board headroom floors

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

## Sprint 0: every module placed (dev 14a8059)

§2.2.1 places all 179 tracked files: `runtime/`, `device/`, the `moyhost_*` C shims, board-authored Python under `firmware/*/modules/`, and `firmware/web_runner/`'s Python.

**Lines by placement** (`wc -l`, 2026-10-05; split files counted on their own):

| group | sprint | lines | files |
|---|---|---|---|
| spine | 2 | 718 | 5 |
| input | 3 | 4,900 | 12 |
| audio | 3 | 531 | 1 |
| glass | 3 | 6,067 | 11 |
| storage | 1b/3 | 119 | 1 |
| frame tail | 3 | 7,682 | 14 |
| radios and links | 3 | 8,073 | 18 |
| store | 1b | 6,339 | 11 |
| cart path | 4 | 5,721 | 11 |
| roles | 5 | 2,863 | 4 |
| toolkit | 6 | 2,247 | 3 |
| window managers | 7 | 3,211 | 4 |
| **OS, non-split** | | **48,471** | 95 |
| split | several | 13,521 | 13 |
| app (stays Python) | — | 28,021 | 34 |
| host-only | — | 5,818 | 21 |
| bring-up | open | 1,196 | 16 |

- Sprint 3 is the heaviest: 24,259 lines in files that cross only there.
- The split files, largest first: `console.py` 4,314; `artwork.py` 1,543; `chrome.py` 1,279; `device_boot.py` 1,252; `moycore_glue.py` 1,082; `widgets.py` 952; `project.py` 762; `wm.py` 612; `audio.py` 511; `layers.py` 392; `desktop_spine.py` 363; `moy_image.py` 311; `p4_desktop.py` 148.
- §3's ~45,000 sits between the non-split OS total for `runtime/` + `device/` alone (42,452) and that total plus the splits.
- The app figure, 28,021, is above §3's ~23,000. The difference is app-support modules: the editor cores, `op_history`, `ticks`, `text_console`.

**Open placements (owner; each answered before its group's sprint starts).** 27 files, 5,138 lines:

1. **The Python cart namespace** (`runtime/cart_api.py`, `device/device_api.py`, `runtime/cart_verbs.py`). Does `make_api` stay as the Python runtime's thin binding? Or does the kernel install the verb table into a Python cart's globals, the way libmoy does for Lua and wasm?
2. **The web-console screen** (`runtime/web_console_ui.py`, `runtime/moy_qr.py`). It is OS, because the glass parks on it while no app runs. It draws with `runtime/ui.py`. Does it cross in sprint 3 without the toolkit, or wait for sprint 6?
3. **`runtime/update_ui.py`.** Is the firmware-update flow an OS screen that crosses with `device/moy_ota.py`, or a Settings screen that stays Python above a native updater?
4. **Bring-up and boot entry** (`device/boot_shell.py`, each board's `boot.py`, `main.py` and `moybyte_shell.py`, the smoke modules). With a native loop as the boot entry, do the REPL smoke modes become native bring-up modes, dev-channel words, or stay Python probes?
5. **The Zero's own Python** (`zero_host.py`, `zero_gpio.py`, `zero_setup.py`). The Zero runs no app, so the memory goal does not reach it. Its work is still OS by the rule. Does it cross in sprint 3, or stay Python as the one board with nothing to free?

**Judgement calls made without marking them open (veto any):**
- spine (2): `moybuf.py`, `console_settings.py`
- store (1b): `cart_files.py`
- glass (3): `palette.py`, `surface.py`
- cart path (4): `players.py`, `console_notices.py`, `achievements_ui.py`
- apps: `cart_index.py`, `getcarts_app.py`, `text_console.py`, `launcher_layer.py`
- app support: `ticks.py`

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

## Every sprint opens with a carve (owner, 2026-10-05; dev 49b74b1)

§6 now opens each sprint with a carve in Python, before any native code is written:

1. The modules §2.2.1 marks as split along the sprint's line are split into files.
2. The crossing components take the native interface: handles, not objects (§4.3).
3. Traces and host tests pin that interface.

The crossing then swaps the implementation under unchanged tests. Carves run one sprint ahead. The 1b carve runs before the 1a language spike, so both languages are written against the same pinned interface.

**Why no general clean-up first.** Each sprint deletes the Python it replaces, and copy-paste is already low. Measured 2026-10-05 with jscpd 4 (min 6 lines / 50 tokens):

| | lines | clones | duplicated |
|---|---|---|---|
| Python, OS side (`runtime/`, `device/`, board modules) | 92,980 | 37 | 511 lines (0.6%) |
| our own C (`native/`, vendored excluded) | 8,843 | 3 | 35 lines (0.4%) |

- The largest clone is `runtime/input.py` and `device/moybyte/input.py`, about 250 lines. The two are kept apart deliberately; the module headers say why.
- Next come two pairs of about 40 lines each: `lua_binding.py` / `wasm_binding.py` and `device_wifi.py` / `host_api.py`.
- A line-window count with comments and docstrings stripped puts it at 2.3% (6-line windows).

The repetition that matters is structural rather than copy-paste: host and device twins (`host_canvas.py` / `device_canvas.py`, `host_api.py` / `device_api.py`, the two `input.py`, about 1,600 lines of ctypes bindings mirroring C). One native kernel built for the boards, the host and the browser removes most of these by construction.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

## Sprint 0: flash costed. P4 repartition options and every image's headroom (2026-10-05, dev 14a8059)

Built every target from a clean worktree. Headroom is what each `build.sh` prints, against `ota_0` in the board's CSV.

| target | flash | app image | ota_0 slot | headroom | used | store (`vfs`, LittleFS2) |
|---|---|---|---|---|---|---|
| Waveshare P4 | 32 MB | 4,001,280 | 4 MiB | **193,024 B (188 KB) — under the 200 KB #168 warning** | 95.4% | 25,100,288 B (unlisted tail from 0x810000) |
| Guition P4 | 16 MB | 4,028,848 | 4 MiB | **165,456 B (161 KB) — under the warning** | 96.1% | 8,323,072 B (unlisted tail) |
| T-Deck | 16 MB | 3,802,064 | 5 MiB | 1,440,816 B (1,407 KB) | 72.5% | 6,160,384 B |
| Guition S3 | 16 MB | 3,769,184 | 5 MiB | 1,473,696 B (1,439 KB) | 71.9% | 6,160,384 B |
| Zero | 8 MB | 2,517,408 | 2.75 MiB | 366,176 B (357 KB) | 87.3% | 2,490,368 B |

No board has unused flash: everything after the head is the two OTA slots, then the store.

**What is in each image**

- **Web bundle:** 808,334 B on every image. That is 20% of a P4 image, 21% of an S3's and 32% of the Zero's. 91% of it is `micropython.wasm.gz` (739,440 B). It has grown from 609,268 B (`gen_web_blob.py`'s docstring) and 627,373 B (2026-08-29).
- **The Zero has fallen fast:** from 725,200 B of headroom (2026-08-29) to 366,176 B.
- **Frozen bytecode** (`frozen_content`):

| image | frozen | of image |
|---|---|---|
| Waveshare P4 | 814,652 B | 20% |
| Guition P4 | 840,445 B | 21% |
| T-Deck | 804,643 B | 21% |
| Guition S3 | 785,865 B | 21% |
| Zero | 282,111 B | 11% |

- §7's "0.35–0.5 MB deleted" is 43–60% of a console's frozen set.
- The largest IDF components on the Waveshare P4:

| component | size |
|---|---|
| esp_hosted | 160,634 B |
| lwip | 143,399 B |
| libmoy_wamr | 107,714 B |
| mbedcrypto | 94,953 B |
| bt | 94,675 B |
| esp_eth | 84,627 B |

**Against §7's estimate**

| kernel growth | Waveshare P4 | Guition P4 | T-Deck, Guition S3 | Zero |
|---|---|---|---|---|
| +0.15 MB (low end) | 35 KB left | **8 KB left** | fits | not exposed |
| +0.5 MB (high end) | overflows | overflows | fits | overflows (bundle growth only) |

- The S3 consoles keep about 0.9–1.3 MB either way.
- The Zero is exposed only to the bundle's growth, because the `runtime/` share isn't frozen into it.
- A P4 repartition is needed before the first sprint that grows the image.

**P4 options**

The store is the only thing that can pay. Growing each slot by S moves the store up and shrinks it by 2S. Two CSV lines change per board, and no code.

| slot pair | Waveshare headroom | Waveshare store after (loss) | Guition P4 headroom | Guition P4 store after (loss) |
|---|---|---|---|---|
| 4.5 MiB | 717,312 B | 22.94 MiB (−4.2%) | 689,744 B | 6.94 MiB (−12.6%) |
| 5 MiB | 1,241,600 B | 21.94 MiB (−8.4%) | 1,214,032 B | 5.94 MiB (−25.2%) |
| 6 MiB | 2,290,176 B | 19.94 MiB (−16.7%) | 2,262,608 B | 3.94 MiB (−50.4%) |
| 7 MiB | 3,338,752 B | 17.94 MiB (−25.1%) | 3,311,184 B | 1.94 MiB (−75.6%) |
| 8 MiB | 4,387,328 B | 15.94 MiB (−33.4%) | does not fit | — |

Levers that need no table change (owner's call):

- **Take the bundle off the image:** +808 KB on every board. The serve path already prefers storage (`moy_webhost._asset`), but this reopens the stale-bundle problem `gen_web_blob.py` ended.
- **One app slot with no OTA:** 8 MiB, with no store loss, but no OTA and no rollback (#53).

**What a repartition costs at each board**

- **OTA cannot carry it.** `device/moy_ota.py` writes only the next app slot, and nothing in the tree writes the table at 0x8000 or the bootloader. The release manifest is table-blind.
- **An old-table board loops.** Once an image passes 4 MiB, a board still on the old table is offered the update and refuses it in `begin_download` (`image > slot`). It is offered it again at every check, because the manifest cannot say "needs a cable flash".
- **The store does not survive.** A LittleFS mount needs the block count to match the partition, so any change of size or offset fails the mount. After that the `inisetup` path prints "filesystem appears to be corrupted" every 3 s forever, unless the new store's first sector is erased.
  - The cable path (`board_flash.py`) erases only `otadata`.
  - The site flasher's whole-chip erase is unticked by default.
  - A repartition therefore needs a whole-chip erase, and everything on the store goes: carts, saves, `wifi.json`, the BLE bond. Seeds re-seed.
  - There is no board-to-host store backup tool.
- **The bootloader does not change.**
- **What to change:**
  - both CSVs: `partitions-moybyte-p4.csv` l.5–7, `partitions-moybyte-guition-p4.csv` l.6–7
  - the comments in both `build.sh` files, both `sdkconfig.board` files and both READMEs
  - `MOYBYTE_APP_SLOT_BYTES` prototypes a slot size without touching the CSV.

**Not measured:** how much of each P4's store is in use (a `statvfs` over the dev channel), and the size of the kernel's own browser wasm.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

## Sprint 0: the stop inventory, and embed over fork (dev 993b2c9)

§4.4 is now an inventory table. Each row gives the item, its file and symbol, what the soft reset does today, what a stop must do, and the sprint that owns it. The order a stop must follow comes after the table. §1.6 is corrected: `patches/esp32_native_code_free.patch` already makes `esp_native_code_free_all` callable outside the soft reset.

**What rev 2's list missed**

- **moycore root pointers.** moycore registers **seven** root pointers, not five. `mp_init` resets none of them, but the collector scans the whole root section, and `gc_init` reuses the first area at the same address. So a stale root marks a random live block, and a stop must zero the root section.
- **Pin IRQs.** `machine_pins_deinit` removes the GPIO ISR of every pin in the table, the kernel's included. A stop may only remove the pins Python registered.
- **The USB-Serial/JTAG RX ISR.** It wakes `mp_main_task_handle` unconditionally. If the VM task is deleted without handing that handle to the kernel, the next byte from the host notifies a freed task. This is fatal, and it only shows with a host sending.
- **Threads.** `mp_thread_deinit` deletes threads wherever they are. The T-Deck's `InputPoller` can die mid-I2C holding the bus, so it has to be stopped cooperatively and joined first.
- **`moy_fold`.** It holds pointers into Python-owned buffers that the core-0 feeder reads band by band. The stop has to drain the feeder, fence the snapshot and disarm the fold before the sweep.
- **Off-heap memory.** On the S3s, the `moy_alloc` registry covers every off-heap byte Python holds: layers, `_LAYER_POOL`, `_LENT_BAKES`, moybuf caches, the fold scratch. A stop can free all of it in one pass after `gc_sweep_all`. `malloc_dma` has no registry, and it matters only for the P4 scan buffers.
- **wasm.** The wasm session task upcalls the VM (`moy_wasm_on_vm`), so `wasm_end` must run first.
- **Finalisers.** `machine.SDCard` (Guition S3) and the legacy I2S feed are torn down by their finalisers during the sweep.
- **What survives unaided.** WiFi survives as it is. Nothing in our code uses `machine.Timer`, `micropython.schedule`, UART, socket callbacks or dupterm.

**Embed, the owner's to confirm.** The kernel defines the entry through the port's `MICROPY_ESP_IDF_ENTRY` and starts and stops MicroPython on a task of its own, still inside the esp32 port build. The literal `ports/embed` drops `machine`, `network`, `bluetooth` and `espnow`.

Against a fork:

- A fork carries a multi-hunk patch over `mp_task`, which is where each release adds teardowns. Every `MPY_TAG` bump becomes a rebase.
- The fork's teardown is wrong for a stop that keeps the kernel up. It sweeps every pin's IRQ, and it has no feeder drain, no registry free, no root zeroing and no first-area free.
- The fork's task can never die, so its stack never goes back to internal SRAM.
- It places the kernel inside MicroPython's task, which is the reverse of §4.2.

The embed's blind spot is a new upstream teardown step. A build guard covers it by diffing `mp_task`'s call list at the pinned tag. The web runner, unix and host builds need nothing from either option.

**Sequencing constraints (not killers)**

1. The Guition S3's `machine.SDCard` finaliser frees SPI3 at every stop, and a failed constructor stays failed until reboot. No production stop ships before sprint 3's native SD gate.
2. The T-Deck poller and shared bus need a T-Deck run of the spike before sprint 4 relies on stops.
3. The BLE keyboard disconnects at every stop until the HID lives below `modbluetooth` (sprint 3).
4. A stop is refused while a WiFi lease or an OTA write is live (sprint 2).
5. The RX-ISR row is tested only with the host writing during the run.

**The spike (next).** It runs on the Guition S3, in `experiments/kernel_stop/`, behind a build switch, and is never published. Its kernel owns the panel feeder and a C touch poll on I2C0. Each cycle leaves a Lua run open, `p8_memory` set, off-heap buffers leaked, the heap grown, native code compiled, a thread blocked, a pin IRQ registered and a fold armed, and the stop has to clean all of it up. Each cycle prints one CSV line from C while the VM is down, with the host writing bytes the whole run.

It passes if all of this holds over 100 cycles in one boot:

- no panic and an unchanged boot id;
- frames presented in both directions;
- the touch poll healthy;
- PSRAM, internal and exec free flat within a tolerance written down before the run.

A control run with the registry free-all disabled must FAIL the flat-memory check.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

## Sprint 0: the meters landed (dev cbebe2c)

**`heapcaps` dev word.** It prints one line:

```
HEAPCAPS psram=T/F/L/W sram=T/F/L/W dma=T/F/L/W gc=H/V/A
```

- **psram / sram / dma:** total / free / largest block / low-water, in bytes, for each caps set.
- **gc:** held, live, and the area count.
- A figure a board doesn't have prints `-`.
- The word runs one full collect.

**PERF `gc=n/us/max`.** Collections in the window, their total pause, and the longest pause. It comes from `tools/patch_gc_meters.py`, which adds one `mp_hal_ticks_us()` to each end of a collect. The same patch adds `gc.pauses()` and `gc.areas()`. The patch is applied on the four consoles; the Zero declines it.

The board pass is green on the T-Deck (42 passed) and the Guition S3 (44 passed).

**First readings, launcher, no WiFi lease (2026-10-05):**

| board | PSRAM total / free / largest / low-water | internal total / free / largest / low-water | GC held / live / areas |
|---|---|---|---|
| T-Deck | 8,388,608 / 3,271,192 / 3,145,728 / 1,658,408 | 258,923 / 55,803 / 18,432 / 2,191 | 4,192,532 / 788,176 / 7 |
| Guition S3 | 8,388,608 / 2,512,380 / 2,162,688 / 883,464 | 276,027 / 35,679 / 26,624 / 11,919 | 4,192,532 / 762,288 / 7 |

- **Collect pause.** One collect stops the frame for 190–203 ms on both boards.
- **No collections** at the idle launcher, or under Brick Siege on the T-Deck over four 2 s windows.
- **Doom.** The Guition S3's free PSRAM at the launcher is 2,512,380 B, against Doom's ~3,046,656 B footprint. The census re-measures this at Player start.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

## P4 boards repartitioned to 6 MiB app slots (owner, 2026-10-05; dev f738797, f596ed5)

Both P4 tables are now `ota_0` 0x600000 at 0x10000 and `ota_1` 0x600000 at 0x610000. The store is the tail from 0xC10000.

| board | app image | slot | headroom | store on glass |
|---|---|---|---|---|
| Waveshare P4 | 4,001,280 B | 6,291,456 B | 2,290,176 B (2236 KB) | 5104 × 4 KB blocks (~19.94 MiB) |
| Guition P4 | 4,028,848 B | 6,291,456 B | 2,262,608 B (2209 KB) | 1008 × 4 KB blocks (~3.94 MiB); 627 free after the 31-cart seed |

Board pass on both boards from f596ed5: p4 59 passed / 1 skipped / 0 failed; guition_p4 50 / 1 / 0.

**The flash guard (f596ed5).** `tools/board_flash.py` now reads the board's partition table (0x8000) before writing and compares where the store lives with the image's table. When the store moves, it erases the new store's first 0x2000 bytes after otadata, so `inisetup` formats it. A board that kept its table keeps its store. An unreadable table stops the flash.

The Guition P4 was migrated through this guard alone, from the old table with no full-chip erase, and booted with a fresh store. The site flasher and the OTA manifest's "needs a cable flash" gap are unchanged.

**The Guition P4's SD card is not a store in this tree.** No P4 board has SD mount code. With a card present, the slot-0 SDMMC driver initialises: 63,864,569,856 B with 512 B sectors. But the card is exFAT, and a read-only `vfs.mount` fails with `OSError(19)`, because this FatFS build does not mount exFAT.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

## Sprint 0: the VM stop spike, embed and fork, 100 cycles + 100 control cycles each, Guition S3 (2026-10-05)

**Verdict: both variants PASS** the gate in `experiments/kernel_stop/README.md`, in one boot each, with the host writing a byte every 50 ms for the whole run: 100/100 cycles reach ready, no panic/WDT/reset, one boot id, frames on glass in every up and down window, zero flush faults, zero touch errors, and **point A bit-flat from cycle 3 to 100**. Both control runs (registry free-all off) fail flat at once, as they must. On timing, **embed and fork are the same machine**. The differences are memory held while the VM is down (below).

Branch `kernel-spike` (local, not pushed): `87794d6e` (the spike), `38c9e253` (RX ring refill + capture script), `f6d5fb9e` (the raw runs: `experiments/kernel_stop/runs/2026-10-05/{embed_1,fork_2}.{log,csv}`, `fork_1.log`).

### Attempts
| attempt | image | result |
|---|---|---|
| embed_1 | `kstop-embed-spike`, boot `beee8fd3`, reset 11 (USB) | **PASS**, 200 rows; host bytes read by the kernel while down: 5,620 |
| fork_1 | `kstop-fork-spike` | **no data**: the capture opened the device node while USB re-enumerated after the flash's reset. That handle read nothing for 540 s and 2,160 writes timed out. The board itself was fine: a probe after a fresh reset found it cycling normally. The procedure now waits 4 s before attaching. |
| fork_2 | same image, reset via `esptool read_mac`, attached 4 s later, boot `4fb1371e`, reset 11 | **PASS**, 200 rows; host wrote 5,656 bytes, the kernel read 5,655 while down |

Before any run, one fix (`38c9e253`): MicroPython's USJ ISR takes a packet only into free ring space, and the VM never reads stdin during a payload. A host writing through a run therefore filled the 260-byte ring and stalled the endpoint for good. The kernel now re-polls the FIFO after draining the ring each down window. **Whoever owns stdin while the VM is down must drain it, or the console's RX dies.**

### Point A, cycle 2 vs 100 and slope (normal runs; T from the README, set before the runs)
| metric | T | embed c2 → c100 | embed slope×98 | fork c2 → c100 | fork slope×98 |
|---|---|---|---|---|---|
| PSRAM free | 16384 | 7,655,432 → 7,655,432 | 0 | 7,589,892 → 7,589,892 | 0 |
| PSRAM largest | 65536 | 7,602,176 → 7,602,176 | 0 | 7,471,104 → 7,471,104 | 0 |
| internal free | 1024 | 151,723 → 151,707 | −1.0 | 134,979 → 134,963 | −1.0 |
| internal largest | 2048 | 77,824 → 77,824 | 0 | 77,824 → 77,824 | 0 |
| internal low-water | — | 119,283 → 119,267 | −1.9 | 119,283 → 119,267 | −1.9 |
| EXEC free | 512 | 119,692 → 119,676 | −1.0 | 102,948 → 102,932 | −1.0 |
| tasks | const | 10 | — | 11 | — |

The only movements in 100 cycles are one-time steps, identical in both variants: the internal largest block drops 4 KB after cycle 1 (81,920 → 77,824); internal and EXEC free drop 16 B once at cycle 3; the low-water mark drops 1,028 B at cycle 2 and 16 B at cycle 4. After that every A value is identical to the byte through cycle 100. The registry is empty after every free (5 entries / 768,000 B freed per cycle). The GC heap is 6 areas / 3,194,748 B before each sweep. One Python pin ISR is removed per stop. moycore is open and the fold armed at every stop; the fence succeeded every time.

### Memory the variants hold while the VM is down (point A)
- **internal SRAM: embed has 16,744 B more free** (151,707 vs 134,963): the fork's `mp_task` is never deleted, so its 16 KB stack and TCB stay. EXEC free differs by the same 16,744 B, since on the S3 that is the same internal memory.
- **PSRAM: embed has 65,540 B more free** (7,655,432 vs 7,589,892): the fork keeps its first 64 KB GC area.
- **tasks: 10 vs 11.**
- At B (payload ready) the two are identical: internal 120,295, PSRAM 3,610,556, EXEC 88,264, 12 tasks.

### Times (normal runs, 100 cycles)
| | embed med (min–max) | fork med (min–max) |
|---|---|---|
| stop, payload return → kernel signalled | 87.3 ms (86.5–88.0) | 87.4 ms (86.7–88.2) |
| start → payload ready | 307.6 ms (307.1–308.0) | 307.5 ms (307.0–307.8) |
| VM gone → A (delete + idle reap) | 6.1 ms | 6.1 ms |
| up window / down window | 742 / 1019 ms | 742 / 1019 ms |
| frames up / down per cycle | 30 / 34 | 30 / 34 |
| touch polls up / down, errors | 37–38 / 51, 0 errors in 200 cycles | same |
| kernel ISR (GPIO44) up / down | 37–38 / 51 every cycle | same |

Most of the 87 ms stop is tearing down what the payload left: thread join including its 20 ms sleep, `lua_close`, sweeping a 3.2 MB heap, freeing 768 KB. Control cycles whose payload had already failed stop in ~7 ms. Start-to-ready is mostly the payload's own work: allocations, 2 MB of bytearrays, the Lua load, the native compile.

### Control runs (cycles 101–200, free-all disabled)
- PSRAM falls 768,020 B a cycle: 5 layer buffers plus 80 B of registry nodes in internal SRAM.
- The payload first fails at cycle 106 with a MemoryError (moy_alloc out of memory, the GC heap unable to grow), and 95 of the 100 control cycles fail.
- PSRAM bottoms out at 128,836 B (embed) and 63,296 B (fork) by cycle 110.
- The machine survives every one of them. Each failed cycle still stops and restarts cleanly: no panic, frames in both windows, touch fine, task count constant. The kernel outlives PSRAM exhaustion.
- `kstop_log.py check` sees it: "a_psram_free: cycle 110 is −5,990,556 from cycle 102".

<details><summary>Point A for every cycle, lossless (a row only where any value changed)</summary>

```
embed -- point A, a row only where a value changed (cycles between repeat the row above)
cycle,a_psram_free,a_psram_big,a_int_free,a_int_big,a_int_low,a_exec_free,a_tasks,reg_freed_n,reg_after_n,ready,gc_areas,gc_area_bytes
1,7655432,7602176,151723,81920,120311,119692,10,5,0,1,6,3194748
2,7655432,7602176,151723,77824,119283,119692,10,5,0,1,6,3194748
3,7655432,7602176,151707,77824,119283,119676,10,5,0,1,6,3194748
4,7655432,7602176,151707,77824,119267,119676,10,5,0,1,6,3194748
100,7655432,7602176,151707,77824,119267,119676,10,5,0,1,6,3194748
101,6887412,6815744,151615,77824,119267,119584,10,0,5,1,6,3194748
102,6119392,6029312,151535,81920,119183,119504,10,0,10,1,6,2965324
103,5351372,5242880,151467,77824,119107,119436,10,0,15,1,6,2197292
104,4583352,4456448,151379,77824,119019,119348,10,0,20,1,5,1433452
105,3815332,3735552,151295,77824,118947,119264,10,0,25,1,4,667496
106,3047312,2949120,151215,77824,118947,119184,10,0,30,0,1,65524
107,2279292,2162688,151123,77824,118947,119092,10,0,35,0,1,65524
108,1511272,1441792,151043,77824,118947,119012,10,0,40,0,1,65524
109,743252,671744,150963,77824,118947,118932,10,0,45,0,1,65524
110,128836,65536,150899,77824,118947,118868,10,0,49,0,1,65524
200,128836,65536,150899,77824,118947,118868,10,0,49,0,1,65524

fork -- point A, a row only where a value changed (cycles between repeat the row above)
cycle,a_psram_free,a_psram_big,a_int_free,a_int_big,a_int_low,a_exec_free,a_tasks,reg_freed_n,reg_after_n,ready,gc_areas,gc_area_bytes
1,7589892,7471104,134979,81920,120311,102948,11,5,0,1,6,3194752
2,7589892,7471104,134979,77824,119283,102948,11,5,0,1,6,3194752
3,7589892,7471104,134963,77824,119283,102932,11,5,0,1,6,3194752
4,7589892,7471104,134963,77824,119267,102932,11,5,0,1,6,3194752
100,7589892,7471104,134963,77824,119267,102932,11,5,0,1,6,3194752
101,6821872,6815744,134871,77824,119267,102840,11,0,5,1,6,3194752
102,6053852,6029312,134791,81920,119183,102760,11,0,10,1,6,2965328
103,5285832,5242880,134723,77824,119107,102692,11,0,15,1,6,2197296
104,4517812,4456448,134635,77824,119019,102604,11,0,20,1,5,1433456
105,3749792,3735552,134551,77824,118947,102520,11,0,25,1,4,667500
106,2981772,2949120,134471,77824,118947,102440,11,0,30,0,1,65528
107,2213752,2162688,134379,77824,118947,102348,11,0,35,0,1,65528
108,1445732,1441792,134299,77824,118947,102268,11,0,40,0,1,65528
109,677712,671744,134219,77824,118947,102188,11,0,45,0,1,65528
110,63296,59392,134155,77824,118947,102124,11,0,49,0,1,65528
200,63296,59392,134155,77824,118947,102124,11,0,49,0,1,65528

```
</details>

### `kstop_log.py compare embed_1.log fork_2.log`
```
metric                  embed med [c2 -> last]         fork med [c2 -> last]
start_ready_us       307645 [307891 -> 307911]     307540 [307798 -> 307811]
stop_us                 87342 [87906 -> 87437]        87402 [87431 -> 87357]
reap_us                    6111 [6122 -> 6114]           6091 [6098 -> 6088]
a_psram_free      7655432 [7655432 -> 7655432]  7589892 [7589892 -> 7589892]
a_psram_big       7602176 [7602176 -> 7602176]  7471104 [7471104 -> 7471104]
a_int_free           151707 [151723 -> 151707]     134963 [134979 -> 134963]
a_int_big               77824 [77824 -> 77824]        77824 [77824 -> 77824]
a_int_low            119267 [119283 -> 119267]     119267 [119283 -> 119267]
a_exec_free          119676 [119692 -> 119676]     102932 [102948 -> 102932]
a_tasks                          10 [10 -> 10]                 11 [11 -> 11]
b_psram_free      3610556 [3610556 -> 3610556]  3610556 [3610556 -> 3610556]
b_int_free           120295 [120311 -> 120295]     120295 [120311 -> 120295]
b_exec_free             88264 [88280 -> 88264]        88264 [88280 -> 88264]
b_tasks                          12 [12 -> 12]                 12 [12 -> 12]
reg_freed_b          768000 [768000 -> 768000]     768000 [768000 -> 768000]
gc_areas                            6 [6 -> 6]                    6 [6 -> 6]
gc_area_bytes     3194748 [3194748 -> 3194748]  3194752 [3194752 -> 3194752]
up_frames                        30 [30 -> 30]                 30 [30 -> 30]
down_frames                      34 [34 -> 34]                 34 [34 -> 34]
```

### The two variants as built (build phase)
| | embed | fork | normal console |
|---|---|---|---|
| app image (the runs' builds, no browser bundle) | 2,978,064 B | 2,977,760 B | 2,960,704 B |
| over the console | +17,360 B | +17,056 B | — |

- **fork:** `fork_mp_task.patch` is 5 hunks, **+20 / −30 lines in `ports/esp32/main.c`**. It applies after `patches/esp32_native_code_free.patch`, with no fuzz, failing on a moved anchor.
  1. includes `kstop.h`;
  2. at `soft_reset:`, waits for the kernel and takes the RX wake handle back;
  3. runs the payload and its `close()` in place of `boot.py`, `main.py` and the REPL (the `soft_reset_exit:` label goes);
  4. teardown: the cooperative stop first; PWM, the pin sweep, the I2C target, `machine_deinit` and socket events moved before `gc_sweep_all`; the Python-only pin sweep in place of `machine_pins_deinit`; the registry freed after the sweep;
  5. after `mp_deinit`, the root section zeroed and the kernel signalled.

  Plus `kstop_fork.c`, 46 lines: the kernel starts from `MICROPY_BOARD_STARTUP`. `mp_task` lives forever and keeps its first area. The port's "MPY: soft reboot" line still prints every cycle.
- **embed:** `kstop_embed.c`, 207 lines.
  - **Copies:** `mp_task`'s one-time prelude (20 lines) and `platform_mbedtls_time` (static in `main.c`), plus the per-start body and teardown (68 non-comment lines), with 11 `KSTOP`-marked differences.
  - **Calls:** `boardctrl_startup`, `usb_serial_jtag_init`, `machine_init`, `mbedtls_platform_set_time`, `esp_event_loop_create_default`, `mp_thread_init`, `mp_cstack_init_with_top`, `gc_init`, `mp_init`, `readline_init0`, `machine_pins_init`, `machine_i2s_init0`, `pyexec_frozen_module`, `mp_bluetooth_deinit`, `espnow_deinit`, `machine_uart_deinit_all`, `machine_timer_deinit_all`, `esp32_pcnt_deinit_all`, `mp_thread_deinit` (backstop), `machine_pwm_deinit_all`, `mp_machine_i2c_target_deinit_all`, `machine_deinit`, `socket_events_deinit`, `gc_sweep_all`, `esp_native_code_free_all`, `mp_deinit`.
  - **Reimplements:** `app_main` (the port's is renamed through `MICROPY_ESP_IDF_ENTRY` and never runs), `mp_task`, and `machine_pins_deinit` (as the Python-only sweep).
  - **Owns:** the first area (allocated and freed per start) and `mp_main_task_handle`.
- **Shared by both:** `kstop_kernel.c` (629 lines: kernel task, panel, touch, ISR, recorder, VM-service steps) and the payload. Entry points compiled only under `MOY_KSTOP` (+173 lines in all): `moy_axs` (+130: C init without raises, GIL-free present and fence), `moycore` (+19: stop hook, `close()` then the PICO-8 pointers), `moy_alloc` (+24: registry free-all). `build.sh` +8 (the switch).
- **Without `MOYBYTE_KSTOP` the normal build is unchanged:** `compile_commands.json`, `sdkconfig` and the frozen manifest are byte-identical to the pre-change build, and the app image differs only in the embedded ELF hash and the image digest.

### What the source said that §4.4 did not
- `moy_flush_drain` and the fold fences release and retake the GIL. Called from a kernel task with the VM down, that would leave the kernel holding the next VM's GIL, so the kernel has its own GIL-free drain and fence.
- §4.4's stop order is not the port's: the port runs PWM, pins, the I2C target, `machine_deinit` and socket events *after* `gc_sweep_all`. Both variants follow §4.4, so Python pin ISRs are gone before the sweep frees their handlers.
- `gc_sweep_all` already frees every heap area but the first, because it frees empty areas. Freeing the first area is the only extra free.
- The RX ISR also schedules a KeyboardInterrupt on the interrupt character, so the down step disarms it (`mp_interrupt_char = -1`) along with moving the wake handle.
- The kernel installs the GPIO ISR service first. The port's `machine_pins_init` then logs "already installed" once, which is harmless.
- MicroPython uses the legacy I2C driver, and `sdkconfig.base` skips the legacy/new conflict check. The kernel's `i2c_master` on I2C0 is safe only because Python never constructs `I2C(0)`.

### After the runs
- **Restored** with the full console image, built in the same worktree with its browser console baked in (`tools/board.py pass guition_s3`): built, flashed and booted to the launcher, app image 3,769,184 B.
- The first suite run on it failed 15 tests, all on state left by the run before it, not by the image:
  - the board had come up with a `webconsole` layer open and WiFi held, so 13 tests failed on the WiFi lease and the stack;
  - 2 more failed on the wasm signature-refusal notice.
- After `tools/board.py guition_s3 reboot` to a clean launcher, `tools/board.py pass guition_s3 --no-flash`: **44 passed, 1 skipped, 0 failed**.
- The port is released.

### Open for the decision
- Both lifecycles hold flat for 100 stops. **What separates them is what each holds while the VM is down: fork keeps 16.4 KB internal SRAM (the task) and 64 KB PSRAM (the first area). They do not differ in time.**
- The fork carries a 5-hunk patch over `mp_task` that a tag bump must rebase.
- The embed carries a copied prelude and teardown that a tag bump must re-diff. The §4.4 call-list guard is not built in either.

### nikola-j — 2026-10-05

## Sprint 0: the memory census, S3 boards (2026-10-05)

The census by owner for doc §1, §4.4's off-heap rows, §4.6 and §6's sprint 0 gate, on the T-Deck and the Guition S3. Every number below is raw, read on glass; the tables at the end carry each boot.

**How it was taken.** Branch `kernel-census`, commit `f37c5f23` on dev 79e559b, not pushed (`gc.area_map()`/`gc.growths()`/`gc.refs()` via `tools/patch_gc_census.py`, `moy_alloc.live()`, the boot trace in `device/mem_census.py`, the driver `tools/mem_census.py`, whose header is the protocol). The protocol boots ran 10:53–11:08 on images of the same meters over dev 9e6d504: per board 5 **fresh** boots (reboot, trace, snap at the launcher after 10 s, off-heap owners, Doom's fit) and 5 **after** boots (the same, then the scripted session -- Star Catcher, Sky Run, Hop Quest, the store's first Lua cart, Artwork, Files, Calc, Settings, the Editor on Star Catcher, Brick Siege, each left back to the launcher with a brief after it -- then a snap, the owners and Doom's fit). Boots armed `lite` (no collect at a mark). The extra runs, on this branch's images (T-Deck 13:40–14:20, Guition S3 14:30–15:05 once the stop/start spike released it): `scan`, `launcher`, `pauses`, `sram`, a boot armed `live` on both; `cut-boot`, per-cart SRAM reads and a sys.path A/B on the T-Deck; a leak bisection on the Guition. Snap = one `gc.collect()`; areas/held/alloc read before it, live after. PSRAM/internal/DMA are `heap_caps` (free/largest/low-water). The registry is `moy_alloc`'s (count / bytes).

### The answers

**1. The boot peak's owner is the shelf scan** (`DeviceBoot`'s store step: `seed_any` then `moy_carts.scan(root, src=False)`), on both boards, every boot.
- Stores: T-Deck **87 carts** (`/sd/moybyte/carts`), Guition S3 **84 carts** (`/sd/carts`).
- The heap grows 1 → 7 areas, 65,536 → **4,192,532 B held**, on every one of the 20 boots, the same six areas each time (areas 2–3 during the imports, area 4 of 262,160 B during the seed). T-Deck: areas 5–7 (524,096 / 1,048,032 / 2,095,904 B) are added inside the scan (seeded → carts); the 2 MB 7th at 13.4–13.8 s for a **23,296 B** request. Guition: areas 5–6 inside the scan; the 7th (2,095,904 B) between `store` and `workstation`, for a **76,800 B** request -- the Workstation's first big allocation, made while the unslimmed catalogue is still live. The scan itself takes 13,895–14,169 ms on the T-Deck and 8,357–8,436 ms on the Guition; the seed 1,549–1,629 / 793–1,002 ms.
- Live bytes by step (the `live` boots, T-Deck / Guition): imports **165,952 / 163,312**; panel, spine, splash, inputs 30,048 / 38,112; seed (incl. the PICO-8 machine's reserve) **115,088 / 109,792**; **the scan 1,541,456 / 1,533,824** (live 1,855,504 / 1,852,528 at its end); Workstation (launcher, layers, WM) **133,456 / 135,072**; `wired` (`slim_carts`) **−1,322,160 / −1,326,544**; link 2,384 / 2,384; ota 5,408 / 5,376; webhost 6,640 / 6,656; dev channel 2,512 / 2,464; BLE keyboard start (Guition) 1,168; rd-entry 896 / 5,344; the rest under 1 KB each; the first frames (covers, caches) 35,312 / 54,448. Live peak **1,989,824 / 1,988,368 B**; live at the launcher **722,736 / 736,672 B**.
- The `scan` verb re-runs the scan on a live console: T-Deck **87 carts hold 1,539,232 B live, 12,621 ms**; Guition **84 carts, 1,533,904 B, 7,501 ms**; string bytes by field (both): sprites 540,214, map 262,482, images ~52–54 K, flags 33,280. The slimmed catalogue keeps 50,691 / 48,675 string bytes.
- Held minus live at the fresh launcher: T-Deck 4,192,532 − 717,904…719,936 = **~3.47 MB**; Guition 4,192,532 − 731,440…731,616 = **~3.46 MB**. All of it is the scan's peak: the areas it added stay because survivors sit in them -- at the T-Deck's launcher area 5 holds 48,160–56,368 B live of 524,096, area 6 99,008–99,136 of 1,048,028, area 7 130,432–130,448 of 2,095,896 (Guition: 42,512–48,832 / 124,720–124,992 / 95,184). A scan whose peak fit in six areas would leave 2,096,628 B held.
- Who keeps the 718 KB live: the `cut` (each `ws` attribute dropped, then each module's globals, a collect after each) attributes only 188,624 B: the frame loop's own locals (the spine's `Desktop`, the pump, the dev channel's scope, bound methods cached on them) hold the console a second time, so the 192 `ws` drops free nothing and **529,008 B stay live after every drop**. Module globals it does name: `moycore_glue` 95,728 (the PICO-8 machine's 64 KB + 0x4300 B, reserved at boot ahead of the scan), `blocks` 17,632, `console` 12,928, `lua_ext` 12,016, `editors_sheet` 9,376, `ui` 6,736, `cart_index` 5,040, `moy_carts` 4,512 (full list below). The per-step live table above is the attribution that holds.

**2. Off-heap by owner.** At the fresh launcher: T-Deck 25 buffers / **305,765 B** (`launcher_layer._lib_cache` 153,600; covers 140,645 = `_src` ×17 60,773 + `_cache` ×5 40,960 + `_buf` 38,912; the home bar strip 11,520). Guition 24 / **622,366 B** (`_lib_cache` 307,200; the game canvas 153,600; covers 127,006; the home bar strip 34,560). **`_LAYER_POOL` empty** on both; `_LENT_BAKES` empty; nothing unowned. After the session: T-Deck 32 / **941,413 B**, Guition 32 / **1,482,782 B** (tables below; `_LAYER_POOL` first).

**3. What the session retains** (PSRAM free lost, fresh → after, the same to within 0 B over 5 boots; the GC heap's held bytes do not move on either board):

| owner | T-Deck B | Guition S3 B |
|---|---|---|
| `_LAYER_POOL` (Sky Run's 384,000; Hop Quest's 153,600 on the T-Deck -- on the Guition the new 320×240 fold scratch took that one back out at Brick Siege) | **537,600** | **384,000** |
| **leaked fold scratch**: no Python path and no heap block (`gc.refs` → none) holds them (below) | 0 | **186,368** |
| `_fb_sc._snap_scratch`, the fold's current scratch (and `_bg_gc` on the T-Deck), first made by the first scaled cart | 63,488 | 153,600 |
| bar strips for the app/settings/menu bars (one per bar, kept) | 34,560 | 103,680 |
| `_run_canvas_cache[(128, 128)]` | 0 | 32,768 |
| audio backend, made at the first cart (not in the registry) | 34,336 | 0 |
| C-side, at Brick Siege, not in the registry | 7,912 | 7,912 |
| `heap_caps` headers of the new buffers | 28 | 32 |
| **total PSRAM free lost** | **677,924** | **868,360** |
| largest block lost | 983,040 (3,538,944 → 2,555,904) | 1,114,112 (2,883,584 → 1,769,472) |

**The Guition's unowned bytes are a leak, found and bisected on glass**: `DeviceCanvas`'s fold path (`device/device_canvas.py`, the `snap_scale_fold` branch) replaces `_snap_scratch` with a new `_LayerComp` when the game's geometry changes (`scr = self._snap_scratch = _LayerComp(gw, vh, g)`; `_view_scratch` the same way) without `release()` on the old one, so the old off-heap buffer stays in the registry with nothing holding it. On a fresh Guition: Hop Quest → 26 buffers / 929,566 B, PSRAM free 2,623,744; Lua 12242 (128×128) → the 320×240 scratch (153,600) unowned; Brick Siege (320×240) → takes the pooled 153,600 for a new scratch and leaves the 128×128 one (32,768) unowned; a second Lua → Brick Siege cycle → 30 / 1,181,470 B, free 2,363,900, four unowned (2 × 153,600, 2 × 32,768). **Every change between a scaled 128×128 cart and a scaled 320×240 one leaks the previous scratch, without bound.** Without a Lua cart between them (Hop Quest → Brick Siege ×3, and Hop Quest → Editor → Brick Siege) nothing leaks; on the T-Deck a 320×240 cart needs no snap, so the session never changes the scratch's geometry there (Hop Quest → Brick Siege ×3: registry flat at 26 / 459,365). Not fixed in this phase (a buffer-lifecycle change on the fold path wants its own on-glass pass): releasing the old scratch after `comp.fold_fence()` and before the replacement is the change.

So #158's "~200 KB, retained not fragmented" is, with this session, 677,924 B on the T-Deck, **79 % of it `_LAYER_POOL`** -- §10 question 4's condition ("the census names it as the T-Deck's retained memory") is met. The largest block falls at the Lua step on both boards (T-Deck 2,949,120 → 2,555,904), where the 63,488/65,536 B of new buffers land inside the big free run. The GC heap's live bytes also grow, inside the held areas (no PSRAM cost): T-Deck 717,936 → 973,232…973,280, Guition 731,488 → 951,008…951,248; the steps that add them are Artwork (+129,968 T-Deck) and the Editor (+61,216).

**4. Doom's fit** -- the Player's own `memory()` at its fit check, against `footprint()` = **2,905,822 B total, 1,814,176 B block** (the store's module is `main.esp32s3.f2.aot`, 695,269 B: file 1,758,208 + pool 262,144 + 173,817 + module 695,269 + stack 16,384; block = heap_block(1,758,208)). §1.1's 3,046,656 B was for the 789 KiB module.

| board | when (5 boots each) | free B | largest B | margin total / block B | loads |
|---|---|---|---|---|---|
| T-Deck | fresh | 3,525,404 | 3,473,408 | +619,582 / +1,659,232 | **5 of 5** |
| T-Deck | after the session | 2,881,816 | 2,555,904 | **−24,006** / +741,728 | **0 of 5** ("needs 2.8 MB … has 2.7 MB free") |
| Guition S3 | fresh | 2,931,352 | 2,883,584 | **+25,530** / +1,069,408 | **5 of 5** |
| Guition S3 | after the session | 2,062,992 | 1,769,472 | **−842,830 / −44,704** | **0 of 5** ("… has 1.9 MB free") |

Identical to the byte across each set of 5. **Doom now loads on a fresh Guition S3** (§1.1's estimate said 8–32 KB over; the module shrank to 695,269 B) -- by 25,530 B. The T-Deck after the session is short by 24,006 B; returning `_LAYER_POOL` alone (537,600 B) would clear it. On the Guition after the session the block is short too. A loaded Doom leaves PSRAM at 769,724 B low-water on the T-Deck, 179,772 B on the Guition; checked by hand once more on the T-Deck (cart Doom, no error, PSRAM free 769,724 while it runs).

**5. Launcher import and construction, exit to launcher:**
- Imports, from the trace (inclusive; 10 boots within 1 %): T-Deck `console` **1,055 ms**, whose heaviest child is `block_editor_ui` 447 ms (it pulls `chrome` 343 ⊃ `code_layer` 275 ⊃ `text_modes` 267 ⊃ `moy_carts` 246), then `editors` 99, `cart_index` 83, `player` 67, `moy_sync` 67; `desktop_spine` 112 ms, `moycore_glue` 91 ms; the import phase ends at 1,316–1,325 ms. Guition: `desktop_spine` 411 ms inclusive of `console` 372 ms (`block_editor_ui` 148); the phase ends at 463 ms. `launcher_layer` itself: 8 ms T-Deck, 3 ms Guition.
- The T-Deck imports **~3× slower than the Guition** for the same code, and the trace says why: every import searches `sys.path = ['', '.frozen', '/lib']` and `''` is the flash root, where a failed `stat` costs **2.8 ms** on the T-Deck (20 timed); an extensible built-in (`time`, `os`, `json`, `array`, `io`, `select`) takes 13.2–14.6 ms there against 3.4–4.2 ms on the Guition. A/B on glass, the same module with `'.frozen'` moved first: `moy_qr` 11,853 → 3,700 µs, `perf_line` 10,850 → 2,274 µs, `netplay` 25,651 → 17,490 µs -- **~8.2 ms a frozen module**, over the boot's 146 imports.
- Construction (fresh boot, on the live console): T-Deck `_launcher_items` **1,013 µs** + `Launcher(...)` **527 µs** for 82 items (after a session: 880 + 571 µs); Guition **1,017 + 540 µs** for 79 items. The whole Workstation (launcher, layers, WM) is store → workstation in the trace: 409–411 ms T-Deck (its live +133,456 B), 640–645 ms Guition (which includes the 2 MB growth); `wired` (runtimes → wired, `slim_carts` and the boot loads) 1,142–1,145 / 1,108–1,116 ms.
- Exit to launcher from Star Catcher, fresh boot, 3 runs: T-Deck `ws.exit()` **206, 208, 206 ms**, the launcher frame drawn by **349–393 ms**; Guition **197, 197, 197 ms**, frame by **239–292 ms** (host-polled: upper bounds). Of a 205.0 ms `ws.exit()` on the T-Deck, **200.9 ms is one `gc.collect()`**; on the Guition 189.8 of 193.7 ms (`gc.pauses()` around it). T-Deck after a session: 238–243 ms, frame by 391–441 ms.
- For §10 Q1's VM restart: the boot's non-store part (imports, panel, Workstation, runtimes, wiring with `slim_carts`, radios, webhost, dev channel) is spine done − (carts − rd-entry) = **4,487–4,500 ms on the T-Deck, 3,631–3,831 ms on the Guition**; the whole boot to spine done 19,942–20,285 / 12,789–13,079 ms; lite boots.

**6. Internal SRAM baseline, fresh boot, WiFi AND BLE up** (`sram`: `wifi_hold` + autoconnect -- connected to the AP, `ws.wifi.status()` True -- and the BLE keyboard's `start()` -- `ble.active()` True -- then 15 s; free / largest / low-water):

| | T-Deck internal | T-Deck DMA-capable | Guition internal | Guition DMA-capable |
|---|---|---|---|---|
| fresh launcher (Guition: its BLE keyboard is already up from boot) | 119,951 / 77,824 / 115,851 | 112,235 / 77,824 / 108,135 | 93,615 / 53,248 / 89,627 | 85,899 / 53,248 / 81,911 |
| **WiFi + BLE up** | **21,803 / 13,824 / 21,043** | **14,103 / 13,824 / 13,507** | **47,283 / 31,744 / 46,707** | **39,567 / 31,744 / 38,991** |

- WiFi released (`wifi_release`, status False): internal 21,971 -- WiFi's share does not come back (#158 phase 1 confirmed).
- Other holders the census found: the auto-native exec arena (MALLOC_CAP_EXEC internal) holds the LAST Python cart's machine code until the next compile miss -- **Brick Siege 52,988 B** (100,327 → 47,339 after it ended; Sky Run then gave 13,152 back); the audio backend's core-1 I2S task + Star Catcher's code at the first cart: 19,632 B internal (+34,336 B PSRAM). After the scripted session the T-Deck sits at 44,919–44,935 B internal free, 19,743–19,847 B low-water; the Guition at 32,243–32,319, 31,735–31,943.
- Image change found by this pass: the census patch's 384 B event ring in internal `.bss` failed the T-Deck's idle-desk guard (`test_the_wasm_engine_costs_the_idle_desk_at_most_a_constant`: 120,155 vs ≥120,295); the ring is now taken from PSRAM at the first event (8 B internal), and the T-Deck pass is 42/1/0.

**7. GC pauses** (PERF `gc=` with diag on, ~20 s each; T-Deck on the console the protocol's last after-boot left, Guition on a fresh boot): **0 collections** in every sample -- T-Deck launcher 9 samples, Star Catcher (Python, 61–62 fps) 9, Brick Siege Lua (53–57 fps) 8; Guition launcher 9, Star Catcher (62–63 fps) 9, Brick Siege Lua (53–55 fps) 9. What one costs when it comes: a full collect at the launcher **187,558 µs** T-Deck (live ~0.76 MB in 4.19 MB held), **174,092 µs** Guition; the one inside `ws.exit()` **200,948 / 189,791 µs**; the boot's collections at the first snap (its own collect included): T-Deck 20 collections / 2,161,243–2,162,054 µs / longest 329,065–329,120 µs, Guition 18–19 / 1,804,441–1,890,643 µs / longest 346,888–347,368 µs; the `live` boot's 42 collections (one per mark) 5,949,057 µs, longest 420,330 µs.

### Derived for the gate (the owner's to set)

PSRAM in use when the Player starts a cart on a fresh boot = 8,388,608 − free at the fit check:

| | T-Deck B | Guition S3 B |
|---|---|---|
| in use at the fit check | 4,863,204 | 5,457,256 |
| GC heap held | 4,192,532 | 4,192,532 |
| … of it live at the launcher | ~718,000 | ~731,500 |
| … held but free (the scan's peak) | ~3,474,500 | ~3,461,000 |
| `moy_alloc` registry (launcher, covers, bars; the Guition's game canvas) | 305,765 | 622,366 |
| panel buffers (imports → panel) | 311,304 | 622,852 |
| audio backend | 34,336 | 0 |
| everything else C-side | 19,267 | 19,506 |

- A **cart-available threshold** from the census: Doom's 2,905,822 / 1,814,176 B, fresh AND after the scripted session, is met today only fresh (T-Deck +619,582, Guition +25,530) and missed after (−24,006; −842,830 / −44,704).
- A **kernel fixed share** from the census (C-side PSRAM that is not the VM's heap): panel + audio + other C = **364,907 B T-Deck**, **642,358 B Guition** (+153,600 B for its separate game canvas = 795,958 B), plus the shell's registry at the launcher (305,765 / 622,366 B).
- The one big lever the census names: the GC heap held at the scan's peak, **~3.47 MB per board, 41 % of PSRAM**, of which ~0.72 MB is live.

### Open

- **The fold-scratch leak** (item 3): the fix, and its on-glass pass on both S3s; then the Guition's after-session row loses its 186,368 B.
- **§10 question 4**: `_LAYER_POOL` is 79 % of the T-Deck's retained PSRAM (537,600 B) and 44 % of the Guition's (384,000 B); the owner's call whether it is fixed alone or waits for sprint 3.
- The 7,912 B C-side at Brick Siege's first run (both boards, once a boot), and how the T-Deck audio backend's 34,336 B PSRAM / ~20 KB internal split between the mixer and the core-1 task.
- The cut cannot attribute the 529,008 B the frame loop also holds; a cut that clears the spine's `Desktop`, the pump and the dev channel's scope too would. The `live` boots' per-step table is the attribution used above.
- The T-Deck's import cost: `'.frozen'` ahead of `''` in `sys.path` (~8 ms a module there) is measured, not made.
- Not measured: the P4s (out of this phase), and a second store size (the peak is the catalogue, so a smaller card moves it).

### The data

Raw records on the measuring host: `/tmp/mem_census/{tdeck,guition_s3}.jsonl` (protocol boots) and `{tdeck,guition_s3}.{extra,live,fresh_launcher}.jsonl`, `tdeck.cut.jsonl`, `guition_s3.session2.jsonl` (extra runs); one JSON object per reading, as `tools/mem_census.py`'s header describes.

### T-Deck

Store: 87 carts at `/sd/moybyte/carts`. Boots: 5 fresh (10:53–10:56), 5 after a session (10:57–11:06).

**Boot trace** (armed `lite`: no collect at a mark, so `alloc` counts garbage too; boot 1 of 10, the step's ms the spread over all 10):

| step | t ms (10 boots) | areas | held B | alloc B | PSRAM free B | PSRAM largest B | registry |
|---|---|---|---|---|---|---|---|
| census | 84–86 | 1 | 65,536 | 2,480 | 8,320,372 | 8,257,536 | [0, 0] |
| imports | 1,316–1,325 | 3 | 262,364 | 185,552 | 8,117,612 | 7,995,392 | [0, 0] |
| panel | 1,736–1,746 | 3 | 262,364 | 202,384 | 7,806,308 | 7,733,248 | [0, 0] |
| spine | 1,832–1,843 | 3 | 262,364 | 213,392 | 7,806,088 | 7,733,248 | [0, 0] |
| splash | 1,869–1,879 | 3 | 262,364 | 223,488 | 7,806,088 | 7,733,248 | [0, 0] |
| inputs | 1,875–1,886 | 3 | 262,364 | 224,752 | 7,806,088 | 7,733,248 | [0, 0] |
| stage rd-entry | 1,885–1,896 | 3 | 262,364 | 225,920 | 7,806,088 | 7,733,248 | [0, 0] |
| stage seeded | 3,445–3,515 | 4 | 524,512 | 399,744 | 7,535,748 | 7,471,104 | [0, 0] |
| stage carts | 17,340–17,683 | 7 | 4,192,532 | 2,116,368 | 3,865,720 | 3,801,088 | [0, 0] |
| store | 17,396–17,739 | 7 | 4,192,532 | 2,116,288 | 3,865,720 | 3,801,088 | [0, 0] |
| workstation | 17,807–18,149 | 7 | 4,192,532 | 2,342,960 | 3,865,720 | 3,801,088 | [0, 0] |
| stage console | 17,864–18,206 | 7 | 4,192,532 | 2,343,904 | 3,865,720 | 3,801,088 | [0, 0] |
| runtimes | 17,921–18,263 | 7 | 4,192,532 | 2,344,208 | 3,865,720 | 3,801,088 | [0, 0] |
| wired | 19,063–19,407 | 7 | 4,192,532 | 752,656 | 3,865,720 | 3,801,088 | [0, 0] |
| link | 19,131–19,475 | 7 | 4,192,532 | 755,408 | 3,865,720 | 3,801,088 | [0, 0] |
| ota | 19,198–19,542 | 7 | 4,192,532 | 760,896 | 3,865,720 | 3,801,088 | [0, 0] |
| webhost | 19,356–19,700 | 7 | 4,192,532 | 768,784 | 3,865,644 | 3,801,088 | [0, 0] |
| services | 19,431–19,774 | 7 | 4,192,532 | 769,456 | 3,865,644 | 3,801,088 | [0, 0] |
| dev channel | 19,514–19,857 | 7 | 4,192,532 | 772,288 | 3,865,644 | 3,801,088 | [0, 0] |
| ota check | 19,761–20,104 | 7 | 4,192,532 | 682,192 | 3,865,644 | 3,801,088 | [0, 0] |
| stage desktop-up | 19,821–20,164 | 7 | 4,192,532 | 682,960 | 3,865,644 | 3,801,088 | [0, 0] |
| frames | 19,883–20,226 | 7 | 4,192,532 | 683,152 | 3,865,644 | 3,801,088 | [0, 0] |
| spine done | 19,942–20,285 | 7 | 4,192,532 | 683,952 | 3,865,644 | 3,801,088 | [0, 0] |

**Heap growths** (`gc.growths()`: t ms, the request that failed after a collect, the area added), per boot:

| boot | growths (t ms / request B / area B) | step of the last |
|---|---|---|
| 1 fresh | 303 / 296 / 65,664; 901 / 232 / 131,168; 1954 / 11,806 / 262,160; 4517 / 4,864 / 524,096; 6565 / 16,640 / 1,048,032; 13621 / 23,296 / 2,095,904 | stage seeded → stage carts |
| 2 fresh | 303 / 296 / 65,664; 901 / 232 / 131,168; 1954 / 11,806 / 262,160; 4511 / 4,864 / 524,096; 6554 / 16,640 / 1,048,032; 13597 / 23,296 / 2,095,904 | stage seeded → stage carts |
| 3 fresh | 303 / 296 / 65,664; 901 / 232 / 131,168; 1954 / 11,806 / 262,160; 4514 / 5,120 / 524,096; 6563 / 16,640 / 1,048,032; 13616 / 23,296 / 2,095,904 | stage seeded → stage carts |
| 4 fresh | 303 / 296 / 65,664; 901 / 232 / 131,168; 1954 / 11,806 / 262,160; 4510 / 4,864 / 524,096; 6557 / 16,640 / 1,048,032; 13600 / 23,296 / 2,095,904 | stage seeded → stage carts |
| 5 fresh | 303 / 296 / 65,664; 901 / 232 / 131,168; 1954 / 11,806 / 262,160; 4513 / 5,120 / 524,096; 6563 / 16,640 / 1,048,032; 13617 / 23,296 / 2,095,904 | stage seeded → stage carts |
| 6 after | 303 / 296 / 65,664; 901 / 232 / 131,168; 1954 / 11,806 / 262,160; 4511 / 5,120 / 524,096; 6560 / 16,640 / 1,048,032; 13602 / 23,296 / 2,095,904 | stage seeded → stage carts |
| 7 after | 306 / 296 / 65,664; 908 / 232 / 131,168; 1964 / 11,806 / 262,160; 4427 / 4,864 / 524,096; 6441 / 16,640 / 1,048,032; 13367 / 23,296 / 2,095,904 | stage seeded → stage carts |
| 8 after | 306 / 296 / 65,664; 908 / 232 / 131,168; 1964 / 11,806 / 262,160; 4452 / 4,864 / 524,096; 6468 / 16,640 / 1,048,032; 13404 / 23,296 / 2,095,904 | stage seeded → stage carts |
| 9 after | 306 / 296 / 65,664; 908 / 232 / 131,168; 1964 / 11,806 / 262,160; 4473 / 4,864 / 524,096; 6494 / 16,640 / 1,048,032; 13453 / 23,296 / 2,095,904 | stage seeded → stage carts |
| 10 after | 306 / 296 / 65,664; 908 / 232 / 131,168; 1964 / 11,806 / 262,160; 4496 / 5,120 / 524,096; 6520 / 16,640 / 1,048,032; 13488 / 23,296 / 2,095,904 | stage seeded → stage carts |

**Snaps** (one collect; held/areas/alloc read before it, live after; PSRAM, internal and internal-DMA as free/largest/low-water; registry count/bytes; `gc.pauses()` collections/total µs since boot/longest µs since the last read):

| boot · when | areas | held B | alloc B | live B | PSRAM B | internal B | DMA B | registry | gc pauses |
|---|---|---|---|---|---|---|---|---|---|
| 1 fresh · launcher | 7 | 4,192,532 | 1,114,336 | 719,776 | 3,559,740/3,538,944/3,559,556 | 120,203/77,824/116,039 | 112,487/77,824/108,323 | 25 / 305,765 | 20 / 2,161,672 / 329,069 |
| 1 fresh · after the fit | 7 | 4,192,532 | 830,112 | 754,688 | 3,521,304/3,473,408/769,724 | 106,991/65,536/89,691 | 99,275/65,536/81,975 | 25 / 305,765 | 22 / 2,549,447 / 201,326 |
| 2 fresh · launcher | 7 | 4,192,532 | 1,127,072 | 717,984 | 3,559,740/3,538,944/3,559,556 | 120,155/77,824/116,111 | 112,439/77,824/108,395 | 25 / 305,765 | 20 / 2,161,579 / 329,074 |
| 2 fresh · after the fit | 7 | 4,192,532 | 830,432 | 755,648 | 3,521,304/3,473,408/769,724 | 106,951/65,536/89,651 | 99,235/65,536/81,935 | 25 / 305,765 | 22 / 2,549,539 / 201,389 |
| 3 fresh · launcher | 7 | 4,192,532 | 1,128,272 | 719,872 | 3,559,740/3,538,944/3,559,556 | 120,171/77,824/116,111 | 112,455/77,824/108,395 | 25 / 305,765 | 20 / 2,161,346 / 329,069 |
| 3 fresh · after the fit | 7 | 4,192,532 | 829,664 | 754,928 | 3,521,304/3,473,408/769,724 | 106,967/65,536/89,667 | 99,251/65,536/81,951 | 25 / 305,765 | 22 / 2,549,509 / 201,718 |
| 4 fresh · launcher | 7 | 4,192,532 | 1,125,248 | 717,936 | 3,559,740/3,538,944/3,559,556 | 120,187/77,824/116,023 | 112,471/77,824/108,307 | 25 / 305,765 | 20 / 2,162,054 / 329,120 |
| 4 fresh · after the fit | 7 | 4,192,532 | 829,584 | 755,040 | 3,521,304/3,473,408/769,724 | 106,967/65,536/89,667 | 99,251/65,536/81,951 | 25 / 305,765 | 22 / 2,549,874 / 201,309 |
| 5 fresh · launcher | 7 | 4,192,532 | 1,125,280 | 717,936 | 3,559,740/3,538,944/3,559,556 | 120,171/77,824/116,095 | 112,455/77,824/108,379 | 25 / 305,765 | 20 / 2,161,384 / 329,077 |
| 5 fresh · after the fit | 7 | 4,192,532 | 829,664 | 757,360 | 3,521,304/3,473,408/769,724 | 106,967/65,536/89,667 | 99,251/65,536/81,951 | 25 / 305,765 | 22 / 2,549,474 / 201,318 |
| 6 after · launcher | 7 | 4,192,532 | 1,125,200 | 717,952 | 3,559,740/3,538,944/3,559,556 | 120,171/77,824/116,111 | 112,455/77,824/108,395 | 25 / 305,765 | 20 / 2,161,243 / 329,070 |
| 6 after · after session | 7 | 4,192,532 | 1,006,672 | 973,280 | 2,881,816/2,555,904/2,711,232 | 44,927/31,744/19,743 | 37,211/31,744/12,027 | 32 / 941,413 | 37 / 5,624,114 / 229,623 |
| 6 after · after the fit | 7 | 4,192,532 | 1,072,512 | 983,824 | 2,870,300/2,555,904/2,711,232 | 44,911/31,744/19,743 | 37,195/31,744/12,027 | 33 / 952,933 | 39 / 6,066,452 / 228,503 |
| 7 after · launcher | 7 | 4,192,532 | 1,126,000 | 717,904 | 3,559,740/3,538,944/3,559,556 | 119,935/77,824/115,795 | 112,219/77,824/108,079 | 25 / 305,765 | 20 / 2,161,507 / 329,069 |
| 7 after · after session | 7 | 4,192,532 | 1,006,864 | 973,232 | 2,881,816/2,555,904/2,711,232 | 44,919/31,744/19,827 | 37,203/31,744/12,111 | 32 / 941,413 | 37 / 5,624,858 / 229,345 |
| 7 after · after the fit | 7 | 4,192,532 | 1,072,528 | 983,856 | 2,870,300/2,555,904/2,711,232 | 44,903/31,744/19,827 | 37,187/31,744/12,111 | 33 / 952,933 | 39 / 6,067,692 / 228,590 |
| 8 after · launcher | 7 | 4,192,532 | 1,125,296 | 717,936 | 3,559,740/3,538,944/3,559,556 | 119,943/77,824/115,803 | 112,227/77,824/108,087 | 25 / 305,765 | 20 / 2,161,754 / 329,075 |
| 8 after · after session | 7 | 4,192,532 | 1,006,704 | 973,248 | 2,881,816/2,555,904/2,711,232 | 44,935/31,744/19,847 | 37,219/31,744/12,131 | 32 / 941,413 | 37 / 5,625,137 / 229,724 |
| 8 after · after the fit | 7 | 4,192,532 | 1,072,480 | 983,840 | 2,870,300/2,555,904/2,711,232 | 44,919/31,744/19,847 | 37,203/31,744/12,131 | 33 / 952,933 | 39 / 6,067,571 / 228,575 |
| 9 after · launcher | 7 | 4,192,532 | 1,125,264 | 719,888 | 3,559,740/3,538,944/3,559,556 | 119,943/77,824/115,787 | 112,227/77,824/108,071 | 25 / 305,765 | 20 / 2,161,607 / 329,065 |
| 9 after · after session | 7 | 4,192,532 | 1,006,704 | 973,280 | 2,881,816/2,555,904/2,711,232 | 44,923/31,744/19,803 | 37,207/31,744/12,087 | 32 / 941,413 | 37 / 5,624,786 / 229,672 |
| 9 after · after the fit | 7 | 4,192,532 | 1,072,432 | 983,792 | 2,870,300/2,555,904/2,711,232 | 44,907/31,744/19,803 | 37,191/31,744/12,087 | 33 / 952,933 | 39 / 6,067,602 / 228,564 |
| 10 after · launcher | 7 | 4,192,532 | 1,125,232 | 719,936 | 3,559,740/3,538,944/3,559,556 | 119,927/77,824/115,867 | 112,211/77,824/108,151 | 25 / 305,765 | 20 / 2,161,345 / 329,071 |
| 10 after · after session | 7 | 4,192,532 | 1,007,152 | 973,280 | 2,881,816/2,555,904/2,711,232 | 44,919/31,744/19,747 | 37,203/31,744/12,031 | 32 / 941,413 | 37 / 5,624,545 / 229,639 |
| 10 after · after the fit | 7 | 4,192,532 | 1,072,448 | 983,776 | 2,870,300/2,555,904/2,711,232 | 44,903/31,744/19,747 | 37,187/31,744/12,031 | 33 / 952,933 | 39 / 6,066,850 / 228,500 |

**Areas at the launcher** (fresh boot 1, after a collect; `gc.area_map()`):

| area | held B | live B | largest free run B | allocations |
|---|---|---|---|---|
| 1 | 65,536 | 63,952 | 32 | 2,638 |
| 2 | 65,664 | 63,776 | 32 | 1,692 |
| 3 | 131,164 | 113,904 | 1,152 | 2,352 |
| 4 | 262,148 | 200,528 | 3,968 | 1,520 |
| 5 | 524,096 | 48,160 | 68,256 | 1,336 |
| 6 | 1,048,028 | 99,136 | 80,992 | 2,967 |
| 7 | 2,095,896 | 130,432 | 991,264 | 589 |

After the session (boot 6): area 1 63,984 live of 65,536; area 2 63,920 live of 65,664; area 3 121,536 live of 131,164; area 4 216,096 live of 262,148; area 5 193,616 live of 524,096; area 6 180,912 live of 1,048,028; area 7 133,328 live of 2,095,896.

**Doom's fit** (the Player's own `memory()` at its fit check: free, largest; need = `footprint()`):

| boot | when | free B | largest B | need total / block B | margin total / block B | loaded | notice |
|---|---|---|---|---|---|---|---|
| 1 | fresh | 3,525,404 | 3,473,408 | 2,905,822 / 1,814,176 | 619,582 / 1,659,232 | yes |  |
| 2 | fresh | 3,525,404 | 3,473,408 | 2,905,822 / 1,814,176 | 619,582 / 1,659,232 | yes |  |
| 3 | fresh | 3,525,404 | 3,473,408 | 2,905,822 / 1,814,176 | 619,582 / 1,659,232 | yes |  |
| 4 | fresh | 3,525,404 | 3,473,408 | 2,905,822 / 1,814,176 | 619,582 / 1,659,232 | yes |  |
| 5 | fresh | 3,525,404 | 3,473,408 | 2,905,822 / 1,814,176 | 619,582 / 1,659,232 | yes |  |
| 6 | after session | 2,881,816 | 2,555,904 | 2,905,822 / 1,814,176 | -24,006 / 741,728 | no | Doom needs 2.8 MB of memory to run. This console has 2.7 MB free. |
| 7 | after session | 2,881,816 | 2,555,904 | 2,905,822 / 1,814,176 | -24,006 / 741,728 | no | Doom needs 2.8 MB of memory to run. This console has 2.7 MB free. |
| 8 | after session | 2,881,816 | 2,555,904 | 2,905,822 / 1,814,176 | -24,006 / 741,728 | no | Doom needs 2.8 MB of memory to run. This console has 2.7 MB free. |
| 9 | after session | 2,881,816 | 2,555,904 | 2,905,822 / 1,814,176 | -24,006 / 741,728 | no | Doom needs 2.8 MB of memory to run. This console has 2.7 MB free. |
| 10 | after session | 2,881,816 | 2,555,904 | 2,905,822 / 1,814,176 | -24,006 / 741,728 | no | Doom needs 2.8 MB of memory to run. This console has 2.7 MB free. |

**Off-heap by owner, at the launcher, fresh** (`moy_alloc.live()` matched to the first path reaching each view; total 25 buffers / 305,765 B; `_LAYER_POOL` {}):

| owner | buffers | bytes |
|---|---|---|
| `ws.launcher_layer._lib_cache._buf` | 1 | 153,600 |
| `ws.covers._src[*]` | 17 | 60,773 |
| `ws.covers._cache[*].pix` | 5 | 40,960 |
| `ws.covers._buf` | 1 | 38,912 |
| `ws.bar_layer._bar_strips[home][0][0]._buf` | 1 | 11,520 |

**Off-heap by owner, after the session** (`moy_alloc.live()` matched to the first path reaching each view; total 32 buffers / 941,413 B; `_LAYER_POOL` {'153600': 1, '384000': 1}):

| owner | buffers | bytes |
|---|---|---|
| `device_canvas._LAYER_POOL[384000][0]` | 1 | 384,000 |
| `device_canvas._LAYER_POOL[153600][0]` | 1 | 153,600 |
| `ws.launcher_layer._lib_cache._buf` | 1 | 153,600 |
| `ws.covers._src[*]` | 17 | 60,773 |
| `ws.covers._cache[*].pix` | 5 | 40,960 |
| `ws.covers._buf` | 1 | 38,912 |
| `ws._fb_sc._bg_gc._buf` | 1 | 32,768 |
| `ws._fb_sc._snap_scratch._buf` | 1 | 30,720 |
| `ws.bar_layer._bar_strips[menu][0][0]._buf` | 1 | 11,520 |
| `ws.bar_layer._bar_strips[home][0][0]._buf` | 1 | 11,520 |
| `ws.bar_layer._bar_strips[settings][0][0]._buf` | 1 | 11,520 |
| `ws.bar_layer._bar_strips[app][0][0]._buf` | 1 | 11,520 |

**The session, step by step** (brief after each step, back at the launcher; boot 6; the other four after-boots match within a few hundred bytes):

| step | PSRAM free / largest / low B | internal free / largest / low B | registry | gc held | live B | pool |
|---|---|---|---|---|---|---|
| launcher (fresh) | 3,559,740/3,538,944/3,559,556 | 120,171/77,824/116,111 | 25 / 305,765 | 4,192,532 | 717,952 | {} |
| cart Star Catcher | 3,525,404/3,473,408/3,525,404 | 100,531/59,392/99,439 | 25 / 305,765 | 4,192,532 | 755,872 | {} |
| cart Sky Run | 3,141,400/3,080,192/3,141,400 | 101,563/61,440/99,439 | 26 / 689,765 | 4,192,532 | 759,376 | {'384000': 1} |
| cart Hop Quest | 2,987,796/2,949,120/2,987,796 | 97,575/57,344/94,979 | 27 / 843,365 | 4,192,532 | 758,608 | {'153600': 1, '384000': 1} |
| lua 12242 | 2,924,300/2,555,904/2,711,232 | 95,911/36,864/27,963 | 29 / 906,853 | 4,192,532 | 768,208 | {'153600': 1, '384000': 1} |
| app artwork | 2,912,776/2,555,904/2,711,232 | 95,891/36,864/27,963 | 30 / 918,373 | 4,192,532 | 898,176 | {'153600': 1, '384000': 1} |
| app files | 2,912,776/2,555,904/2,711,232 | 95,891/36,864/27,963 | 30 / 918,373 | 4,192,532 | 898,832 | {'153600': 1, '384000': 1} |
| app calc | 2,912,776/2,555,904/2,711,232 | 95,891/36,864/27,963 | 30 / 918,373 | 4,192,532 | 900,848 | {'153600': 1, '384000': 1} |
| settings None | 2,901,252/2,555,904/2,711,232 | 95,875/36,864/27,963 | 31 / 929,893 | 4,192,532 | 908,176 | {'153600': 1, '384000': 1} |
| editor Star Catcher | 2,889,728/2,555,904/2,711,232 | 98,175/36,864/27,963 | 32 / 941,413 | 4,192,532 | 969,392 | {'153600': 1, '384000': 1} |
| cart Brick Siege | 2,881,816/2,555,904/2,711,232 | 44,927/31,744/19,743 | 32 / 941,413 | 4,192,532 | 974,080 | {'153600': 1, '384000': 1} |

**Imports** (boot 1; µs inclusive of what each imports; the top level, then the heaviest nested):

| module | depth | ms |
|---|---|---|
| console | 0 | 1054.8 |
| desktop_spine | 0 | 112.2 |
| getcarts_app | 0 | 107.2 |
| moy_webhost | 0 | 99.2 |
| moycore_glue | 0 | 90.7 |
| device_audio | 0 | 33.9 |
| moybyte_diag | 0 | 22.0 |
| moy_ota | 0 | 16.7 |
| moy_lua | 0 | 14.9 |
| runtime | 0 | 14.7 |
| select | 0 | 14.6 |
| device_input | 0 | 14.3 |
| block_editor_ui | 1 | 447.4 |
| chrome | 2 | 343.4 |
| code_layer | 3 | 275.3 |
| text_modes | 4 | 266.5 |
| moy_carts | 5 | 245.9 |
| editors | 1 | 98.8 |
| cart_index | 1 | 83.1 |
| moy_sync | 1 | 67.3 |
| player | 1 | 66.6 |
| project | 1 | 63.3 |
| moy_store_base | 6 | 53.6 |
| device_canvas | 1 | 52.8 |

Extensible built-ins (path searched before the built-in): time 13.2 ms, binascii 13.2 ms, json 13.3 ms, array 13.3 ms, os 13.3 ms, machine 8.0 ms, io 14.3 ms, select 14.6 ms.

### Guition S3

Store: 84 carts at `/sd/carts`. Boots: 5 fresh (10:53–10:56), 5 after a session (10:56–11:05).

**Boot trace** (armed `lite`: no collect at a mark, so `alloc` counts garbage too; boot 1 of 10, the step's ms the spread over all 10):

| step | t ms (10 boots) | areas | held B | alloc B | PSRAM free B | PSRAM largest B | registry |
|---|---|---|---|---|---|---|---|
| census | 48–49 | 1 | 65,536 | 2,480 | 8,320,372 | 8,257,536 | [0, 0] |
| imports | 463–465 | 3 | 262,364 | 182,000 | 8,117,612 | 7,995,392 | [0, 0] |
| panel | 662–851 | 3 | 262,364 | 201,696 | 7,494,760 | 7,471,104 | [0, 0] |
| spine | 701–891 | 3 | 262,364 | 206,800 | 7,494,760 | 7,471,104 | [0, 0] |
| splash | 747–937 | 3 | 262,364 | 231,648 | 7,341,156 | 7,340,032 | [1, 153600] |
| inputs | 757–946 | 3 | 262,364 | 233,664 | 7,340,936 | 7,340,032 | [1, 153600] |
| stage rd-entry | 856–1,047 | 3 | 262,364 | 239,840 | 7,340,684 | 7,340,032 | [1, 153600] |
| stage seeded | 1,649–1,858 | 4 | 524,512 | 384,032 | 7,070,344 | 6,946,816 | [1, 153600] |
| stage carts | 10,006–10,294 | 6 | 2,096,636 | 1,930,864 | 5,497,472 | 5,373,952 | [1, 153600] |
| store | 10,033–10,321 | 6 | 2,096,636 | 1,930,784 | 5,497,472 | 5,373,952 | [1, 153600] |
| workstation | 10,673–10,964 | 7 | 4,192,532 | 2,077,440 | 3,400,316 | 3,342,336 | [1, 153600] |
| stage console | 10,734–11,025 | 7 | 4,192,532 | 2,078,496 | 3,400,316 | 3,342,336 | [1, 153600] |
| runtimes | 10,790–11,082 | 7 | 4,192,532 | 2,078,976 | 3,400,316 | 3,342,336 | [1, 153600] |
| wired | 11,906–12,195 | 7 | 4,192,532 | 715,936 | 3,400,316 | 3,342,336 | [1, 153600] |
| link | 11,968–12,257 | 7 | 4,192,532 | 718,688 | 3,400,316 | 3,342,336 | [1, 153600] |
| ota | 12,030–12,319 | 7 | 4,192,532 | 724,176 | 3,400,316 | 3,342,336 | [1, 153600] |
| webhost | 12,118–12,407 | 7 | 4,192,532 | 732,080 | 3,400,240 | 3,342,336 | [1, 153600] |
| services | 12,176–12,465 | 7 | 4,192,532 | 732,320 | 3,400,240 | 3,342,336 | [1, 153600] |
| keyboard | 12,293–12,583 | 7 | 4,192,532 | 733,808 | 3,400,240 | 3,342,336 | [1, 153600] |
| dev channel | 12,361–12,651 | 7 | 4,192,532 | 737,168 | 3,400,240 | 3,342,336 | [1, 153600] |
| ota check | 12,599–12,889 | 7 | 4,192,532 | 677,168 | 3,400,240 | 3,342,336 | [1, 153600] |
| stage desktop-up | 12,663–12,953 | 7 | 4,192,532 | 678,128 | 3,400,240 | 3,342,336 | [1, 153600] |
| frames | 12,729–13,019 | 7 | 4,192,532 | 678,320 | 3,400,240 | 3,342,336 | [1, 153600] |
| spine done | 12,789–13,079 | 7 | 4,192,532 | 679,120 | 3,400,240 | 3,342,336 | [1, 153600] |

**Heap growths** (`gc.growths()`: t ms, the request that failed after a collect, the area added), per boot:

| boot | growths (t ms / request B / area B) | step of the last |
|---|---|---|
| 1 fresh | 131 / 296 / 65,664; 342 / 376 / 131,168; 902 / 11,159 / 262,160; 2625 / 4,864 / 524,096; 4736 / 12,288 / 1,048,032; 10705 / 76,800 / 2,095,904 | store → workstation |
| 2 fresh | 131 / 296 / 65,664; 342 / 376 / 131,168; 902 / 11,159 / 262,160; 2625 / 4,864 / 524,096; 4736 / 12,288 / 1,048,032; 10705 / 76,800 / 2,095,904 | store → workstation |
| 3 fresh | 131 / 296 / 65,664; 342 / 376 / 131,168; 902 / 11,159 / 262,160; 2625 / 4,864 / 524,096; 4736 / 12,288 / 1,048,032; 10705 / 76,800 / 2,095,904 | store → workstation |
| 4 fresh | 131 / 296 / 65,664; 342 / 376 / 131,168; 902 / 11,159 / 262,160; 2625 / 4,864 / 524,096; 4736 / 12,288 / 1,048,032; 10706 / 76,800 / 2,095,904 | store → workstation |
| 5 fresh | 131 / 296 / 65,664; 342 / 376 / 131,168; 902 / 11,159 / 262,160; 2337 / 5,376 / 524,096; 4448 / 12,288 / 1,048,032; 10417 / 76,800 / 2,095,904 | store → workstation |
| 6 after | 131 / 296 / 65,664; 342 / 376 / 131,168; 1093 / 11,159 / 262,160; 2530 / 5,632 / 524,096; 4642 / 12,288 / 1,048,032; 10610 / 76,800 / 2,095,904 | store → workstation |
| 7 after | 132 / 296 / 65,664; 343 / 296 / 131,168; 1093 / 11,159 / 262,160; 2608 / 4,864 / 524,096; 4719 / 12,288 / 1,048,032; 10687 / 76,800 / 2,095,904 | store → workstation |
| 8 after | 132 / 296 / 65,664; 343 / 376 / 131,168; 902 / 11,159 / 262,160; 2625 / 4,864 / 524,096; 4736 / 12,288 / 1,048,032; 10704 / 76,800 / 2,095,904 | store → workstation |
| 9 after | 132 / 296 / 65,664; 343 / 376 / 131,168; 902 / 11,159 / 262,160; 2625 / 4,864 / 524,096; 4736 / 12,288 / 1,048,032; 10704 / 76,800 / 2,095,904 | store → workstation |
| 10 after | 132 / 296 / 65,664; 343 / 376 / 131,168; 902 / 11,159 / 262,160; 2625 / 4,864 / 524,096; 4736 / 12,288 / 1,048,032; 10705 / 76,800 / 2,095,904 | store → workstation |

**Snaps** (one collect; held/areas/alloc read before it, live after; PSRAM, internal and internal-DMA as free/largest/low-water; registry count/bytes; `gc.pauses()` collections/total µs since boot/longest µs since the last read):

| boot · when | areas | held B | alloc B | live B | PSRAM B | internal B | DMA B | registry | gc pauses |
|---|---|---|---|---|---|---|---|---|---|
| 1 fresh · launcher | 7 | 4,192,532 | 1,064,912 | 731,504 | 2,931,352/2,883,584/2,931,148 | 93,315/53,248/89,327 | 85,599/53,248/81,611 | 24 / 622,366 | 19 / 1,883,371 / 347,335 |
| 1 fresh · after the fit | 7 | 4,192,532 | 806,352 | 735,936 | 2,931,352/2,883,584/179,772 | 91,115/49,152/73,815 | 83,399/49,152/66,099 | 24 / 622,366 | 21 / 2,243,334 / 187,136 |
| 2 fresh · launcher | 7 | 4,192,532 | 1,064,528 | 731,520 | 2,931,352/2,883,584/2,931,148 | 93,315/53,248/89,327 | 85,599/53,248/81,611 | 24 / 622,366 | 19 / 1,883,398 / 347,343 |
| 2 fresh · after the fit | 7 | 4,192,532 | 806,304 | 735,888 | 2,931,352/2,883,584/179,772 | 91,115/49,152/73,815 | 83,399/49,152/66,099 | 24 / 622,366 | 21 / 2,243,379 / 187,141 |
| 3 fresh · launcher | 7 | 4,192,532 | 1,062,848 | 731,440 | 2,931,352/2,883,584/2,931,148 | 93,315/53,248/89,327 | 85,599/53,248/81,611 | 24 / 622,366 | 19 / 1,883,298 / 347,334 |
| 3 fresh · after the fit | 7 | 4,192,532 | 805,760 | 735,824 | 2,931,352/2,883,584/179,772 | 91,115/49,152/73,815 | 83,399/49,152/66,099 | 24 / 622,366 | 21 / 2,243,214 / 187,119 |
| 4 fresh · launcher | 7 | 4,192,532 | 1,063,552 | 731,456 | 2,931,352/2,883,584/2,931,148 | 93,315/53,248/89,327 | 85,599/53,248/81,611 | 24 / 622,366 | 19 / 1,883,457 / 347,337 |
| 4 fresh · after the fit | 7 | 4,192,532 | 805,824 | 735,872 | 2,931,352/2,883,584/179,772 | 91,115/49,152/73,815 | 83,399/49,152/66,099 | 24 / 622,366 | 21 / 2,243,454 / 187,158 |
| 5 fresh · launcher | 7 | 4,192,532 | 1,062,688 | 731,520 | 2,931,352/2,883,584/2,931,148 | 93,315/53,248/89,327 | 85,599/53,248/81,611 | 24 / 622,366 | 18 / 1,808,754 / 347,363 |
| 5 fresh · after the fit | 7 | 4,192,532 | 805,936 | 735,936 | 2,931,352/2,883,584/179,772 | 91,115/49,152/73,815 | 83,399/49,152/66,099 | 24 / 622,366 | 20 / 2,168,700 / 187,149 |
| 6 after · launcher | 7 | 4,192,532 | 1,069,376 | 731,520 | 2,931,352/2,883,584/2,931,148 | 93,315/53,248/89,327 | 85,599/53,248/81,611 | 24 / 622,366 | 18 / 1,804,441 / 346,962 |
| 6 after · after session | 7 | 4,192,532 | 996,784 | 951,248 | 2,062,992/1,769,472/1,951,280 | 32,319/29,696/31,747 | 31,259/29,696/30,687 | 32 / 1,482,782 | 35 / 5,020,342 / 214,210 |
| 6 after · after the fit | 7 | 4,192,532 | 1,038,176 | 968,208 | 2,051,468/1,769,472/1,951,280 | 32,303/29,696/31,231 | 31,243/29,696/30,171 | 33 / 1,494,302 | 38 / 5,650,398 / 216,921 |
| 7 after · launcher | 7 | 4,192,532 | 1,074,768 | 731,616 | 2,931,352/2,883,584/2,931,148 | 93,239/53,248/89,251 | 85,523/53,248/81,535 | 24 / 622,366 | 19 / 1,886,655 / 346,959 |
| 7 after · after session | 7 | 4,192,532 | 996,608 | 951,200 | 2,062,992/1,769,472/1,951,280 | 32,299/29,696/31,943 | 31,239/29,696/30,883 | 32 / 1,482,782 | 36 / 5,100,777 / 212,698 |
| 7 after · after the fit | 7 | 4,192,532 | 1,037,984 | 968,144 | 2,051,468/1,769,472/1,951,280 | 32,283/29,696/31,427 | 31,223/29,696/30,367 | 33 / 1,494,302 | 39 / 5,730,668 / 216,854 |
| 8 after · launcher | 7 | 4,192,532 | 1,078,896 | 731,488 | 2,931,352/2,883,584/2,931,148 | 93,239/53,248/89,251 | 85,523/53,248/81,535 | 24 / 622,366 | 19 / 1,890,643 / 346,888 |
| 8 after · after session | 7 | 4,192,532 | 996,416 | 951,056 | 2,062,992/1,769,472/1,951,280 | 32,271/30,720/31,919 | 31,995/30,720/31,643 | 32 / 1,482,782 | 36 / 5,105,993 / 214,169 |
| 8 after · after the fit | 7 | 4,192,532 | 1,038,000 | 968,048 | 2,051,468/1,769,472/1,951,280 | 32,255/30,720/31,403 | 31,979/30,720/31,127 | 33 / 1,494,302 | 39 / 5,735,935 / 216,873 |
| 9 after · launcher | 7 | 4,192,532 | 1,063,984 | 731,456 | 2,931,352/2,883,584/2,931,148 | 93,239/53,248/89,251 | 85,523/53,248/81,535 | 24 / 622,366 | 19 / 1,882,691 / 346,889 |
| 9 after · after session | 7 | 4,192,532 | 997,776 | 951,008 | 2,062,992/1,769,472/1,951,280 | 32,271/30,720/31,919 | 31,995/30,720/31,643 | 32 / 1,482,782 | 36 / 5,097,474 / 214,163 |
| 9 after · after the fit | 7 | 4,192,532 | 1,037,952 | 967,984 | 2,051,468/1,769,472/1,951,280 | 32,255/30,720/31,403 | 31,979/30,720/31,127 | 33 / 1,494,302 | 39 / 5,727,412 / 216,895 |
| 10 after · launcher | 7 | 4,192,532 | 1,062,704 | 731,472 | 2,931,352/2,883,584/2,931,148 | 93,239/53,248/89,251 | 85,523/53,248/81,535 | 24 / 622,366 | 19 / 1,887,347 / 347,368 |
| 10 after · after session | 7 | 4,192,532 | 996,064 | 951,088 | 2,062,992/1,769,472/1,951,280 | 32,243/30,720/31,735 | 31,967/30,720/31,459 | 32 / 1,482,782 | 36 / 5,118,531 / 215,938 |
| 10 after · after the fit | 7 | 4,192,532 | 1,037,744 | 968,032 | 2,051,468/1,769,472/1,951,280 | 32,235/30,720/31,219 | 31,959/30,720/30,943 | 33 / 1,494,302 | 39 / 5,753,591 / 218,551 |

**Areas at the launcher** (fresh boot 1, after a collect; `gc.area_map()`):

| area | held B | live B | largest free run B | allocations |
|---|---|---|---|---|
| 1 | 65,536 | 63,920 | 32 | 2,631 |
| 2 | 65,664 | 63,872 | 32 | 1,681 |
| 3 | 131,164 | 115,760 | 1,968 | 2,474 |
| 4 | 262,148 | 225,504 | 4,112 | 1,029 |
| 5 | 524,096 | 42,656 | 71,872 | 1,489 |
| 6 | 1,048,028 | 124,720 | 69,232 | 2,975 |
| 7 | 2,095,896 | 95,184 | 1,256,512 | 200 |

After the session (boot 6): area 1 63,968 live of 65,536; area 2 63,888 live of 65,664; area 3 121,424 live of 131,164; area 4 235,680 live of 262,148; area 5 157,360 live of 524,096; area 6 211,568 live of 1,048,028; area 7 97,472 live of 2,095,896.

**Doom's fit** (the Player's own `memory()` at its fit check: free, largest; need = `footprint()`):

| boot | when | free B | largest B | need total / block B | margin total / block B | loaded | notice |
|---|---|---|---|---|---|---|---|
| 1 | fresh | 2,931,352 | 2,883,584 | 2,905,822 / 1,814,176 | 25,530 / 1,069,408 | yes |  |
| 2 | fresh | 2,931,352 | 2,883,584 | 2,905,822 / 1,814,176 | 25,530 / 1,069,408 | yes |  |
| 3 | fresh | 2,931,352 | 2,883,584 | 2,905,822 / 1,814,176 | 25,530 / 1,069,408 | yes |  |
| 4 | fresh | 2,931,352 | 2,883,584 | 2,905,822 / 1,814,176 | 25,530 / 1,069,408 | yes |  |
| 5 | fresh | 2,931,352 | 2,883,584 | 2,905,822 / 1,814,176 | 25,530 / 1,069,408 | yes |  |
| 6 | after session | 2,062,992 | 1,769,472 | 2,905,822 / 1,814,176 | -842,830 / -44,704 | no | Doom needs 2.8 MB of memory to run. This console has 1.9 MB free. |
| 7 | after session | 2,062,992 | 1,769,472 | 2,905,822 / 1,814,176 | -842,830 / -44,704 | no | Doom needs 2.8 MB of memory to run. This console has 1.9 MB free. |
| 8 | after session | 2,062,992 | 1,769,472 | 2,905,822 / 1,814,176 | -842,830 / -44,704 | no | Doom needs 2.8 MB of memory to run. This console has 1.9 MB free. |
| 9 | after session | 2,062,992 | 1,769,472 | 2,905,822 / 1,814,176 | -842,830 / -44,704 | no | Doom needs 2.8 MB of memory to run. This console has 1.9 MB free. |
| 10 | after session | 2,062,992 | 1,769,472 | 2,905,822 / 1,814,176 | -842,830 / -44,704 | no | Doom needs 2.8 MB of memory to run. This console has 1.9 MB free. |

**Off-heap by owner, at the launcher, fresh** (`moy_alloc.live()` matched to the first path reaching each view; total 24 buffers / 622,366 B; `_LAYER_POOL` {}):

| owner | buffers | bytes |
|---|---|---|
| `ws.launcher_layer._lib_cache._buf` | 1 | 307,200 |
| `ws._gp_key[1]._buf` | 1 | 153,600 |
| `ws.covers._src[*]` | 16 | 55,326 |
| `ws.covers._buf` | 1 | 38,912 |
| `ws.bar_layer._bar_strips[home][0][0]._buf` | 1 | 34,560 |
| `ws.covers._cache[*].pix` | 4 | 32,768 |

**Off-heap by owner, after the session** (`moy_alloc.live()` matched to the first path reaching each view; total 32 buffers / 1,482,782 B; `_LAYER_POOL` {'153600': 0, '384000': 1}):

| owner | buffers | bytes |
|---|---|---|
| `device_canvas._LAYER_POOL[384000][0]` | 1 | 384,000 |
| `ws.launcher_layer._lib_cache._buf` | 1 | 307,200 |
| `ws._fb_sc._bg_gc._buf` | 1 | 153,600 |
| `ws._fb_sc._snap_scratch._buf` | 1 | 153,600 |
| `ws.covers._src[*]` | 16 | 55,326 |
| `ws.covers._buf` | 1 | 38,912 |
| `ws.bar_layer._bar_strips[menu][0][0]._buf` | 1 | 34,560 |
| `ws.bar_layer._bar_strips[home][0][0]._buf` | 1 | 34,560 |
| `ws.bar_layer._bar_strips[settings][0][0]._buf` | 1 | 34,560 |
| `ws.bar_layer._bar_strips[app][0][0]._buf` | 1 | 34,560 |
| `ws._run_canvas_cache[(128, 128)]._buf` | 1 | 32,768 |
| `ws.covers._cache[*].pix` | 4 | 32,768 |
| reached by no walk: 0x3c8b4a00 (`gc.refs`: [['none']]) | 1 | 153,600 |
| reached by no walk: 0x3c9c0040 (`gc.refs`: [['none']]) | 1 | 32,768 |

**The session, step by step** (brief after each step, back at the launcher; boot 6; the other four after-boots match within a few hundred bytes):

| step | PSRAM free / largest / low B | internal free / largest / low B | registry | gc held | live B | pool |
|---|---|---|---|---|---|---|
| launcher (fresh) | 2,931,352/2,883,584/2,931,148 | 93,315/53,248/89,327 | 24 / 622,366 | 4,192,532 | 731,520 | {} |
| cart Star Catcher | 2,777,748/2,752,512/2,777,748 | 82,063/40,960/81,919 | 25 / 775,966 | 4,192,532 | 737,728 | {} |
| cart Sky Run | 2,393,744/2,359,296/2,393,744 | 82,959/43,008/81,547 | 26 / 1,159,966 | 4,192,532 | 738,496 | {'384000': 1} |
| cart Hop Quest | 2,240,140/2,228,224/2,240,140 | 79,707/36,864/79,563 | 27 / 1,313,566 | 4,192,532 | 738,848 | {'153600': 1, '384000': 1} |
| lua 12242 | 2,174,596/1,769,472/1,951,280 | 80,611/31,744/49,423 | 29 / 1,379,102 | 4,192,532 | 747,248 | {'153600': 1, '384000': 1} |
| app artwork | 2,140,032/1,769,472/1,951,280 | 80,595/31,744/49,423 | 30 / 1,413,662 | 4,192,532 | 878,144 | {'153600': 1, '384000': 1} |
| app files | 2,140,032/1,769,472/1,951,280 | 80,595/31,744/49,423 | 30 / 1,413,662 | 4,192,532 | 878,304 | {'153600': 1, '384000': 1} |
| app calc | 2,140,032/1,769,472/1,951,280 | 80,595/31,744/49,423 | 30 / 1,413,662 | 4,192,532 | 879,936 | {'153600': 1, '384000': 1} |
| settings None | 2,105,468/1,769,472/1,951,280 | 80,579/31,744/49,423 | 31 / 1,448,222 | 4,192,532 | 887,680 | {'153600': 1, '384000': 1} |
| editor Star Catcher | 2,070,904/1,769,472/1,951,280 | 82,879/31,744/49,423 | 32 / 1,482,782 | 4,192,532 | 945,008 | {'153600': 1, '384000': 1} |
| cart Brick Siege | 2,062,992/1,769,472/1,951,280 | 32,319/29,696/31,747 | 32 / 1,482,782 | 4,192,532 | 952,176 | {'153600': 0, '384000': 1} |

**Imports** (boot 1; µs inclusive of what each imports; the top level, then the heaviest nested):

| module | depth | ms |
|---|---|---|
| desktop_spine | 0 | 411.2 |
| moycore_glue | 0 | 54.2 |
| getcarts_app | 0 | 32.4 |
| moy_webhost | 0 | 29.4 |
| moy_ota | 0 | 6.3 |
| guition_panel | 0 | 4.3 |
| select | 0 | 4.2 |
| runtime | 0 | 4.1 |
| dev_channel | 0 | 4.1 |
| moybyte_diag | 0 | 4.1 |
| moy_ble_hid | 0 | 4.0 |
| moybyte.input | 0 | 4.0 |
| console | 1 | 372.2 |
| block_editor_ui | 2 | 147.9 |
| chrome | 3 | 102.6 |
| code_layer | 4 | 78.7 |
| text_modes | 5 | 74.8 |
| moy_carts | 6 | 68.9 |
| lua_ext | 1 | 39.3 |
| editors | 2 | 34.9 |
| artwork | 2 | 31.7 |
| cart_index | 1 | 24.3 |
| blocks | 3 | 22.8 |
| player | 2 | 22.4 |

Extensible built-ins (path searched before the built-in): time 3.4 ms, binascii 3.4 ms, json 3.4 ms, array 3.4 ms, os 3.4 ms, machine 3.9 ms, io 3.6 ms, select 4.2 ms.

### The extra runs

**T-Deck: the boot armed `live`** (a collect at every mark, so each row's `live` is what that step keeps; the collects move the timings and the requests; the six areas added are the lite boots'): growths 308 ms / 296 / 65,664; 912 ms / 232 / 131,168; 2200 ms / 65,536 / 262,160; 4693 ms / 4,864 / 524,096; 6742 ms / 16,640 / 1,048,032; 13777 ms / 23,296 / 2,095,904

| step | t ms | areas | held B | live B | Δ live B |
|---|---|---|---|---|---|
| census | 86 | 1 | 65,536 | 2,064 |  |
| imports | 1,331 | 3 | 262,364 | 168,016 | 165,952 |
| panel | 1,776 | 3 | 262,364 | 179,488 | 11,472 |
| spine | 1,902 | 3 | 262,364 | 187,056 | 7,568 |
| splash | 1,969 | 3 | 262,364 | 196,928 | 9,872 |
| inputs | 2,006 | 3 | 262,364 | 198,064 | 1,136 |
| stage rd-entry | 2,047 | 3 | 262,364 | 198,960 | 896 |
| stage seeded | 3,701 | 4 | 524,512 | 314,048 | 115,088 |
| stage carts | 17,820 | 7 | 4,192,532 | 1,855,504 | 1,541,456 |
| store | 18,361 | 7 | 4,192,532 | 1,855,264 | -240 |
| workstation | 19,276 | 7 | 4,192,532 | 1,988,720 | 133,456 |
| stage console | 19,800 | 7 | 4,192,532 | 1,989,536 | 816 |
| runtimes | 20,324 | 7 | 4,192,532 | 1,989,824 | 288 |
| wired | 21,947 | 7 | 4,192,532 | 667,664 | -1,322,160 |
| link | 22,256 | 7 | 4,192,532 | 670,048 | 2,384 |
| ota | 22,564 | 7 | 4,192,532 | 675,456 | 5,408 |
| webhost | 22,965 | 7 | 4,192,532 | 682,096 | 6,640 |
| services | 23,492 | 7 | 4,192,532 | 682,752 | 656 |
| dev channel | 23,819 | 7 | 4,192,532 | 685,264 | 2,512 |
| ota check | 24,307 | 7 | 4,192,532 | 685,776 | 512 |
| stage desktop-up | 24,610 | 7 | 4,192,532 | 686,304 | 528 |
| frames | 24,917 | 7 | 4,192,532 | 686,464 | 160 |
| spine done | 25,220 | 7 | 4,192,532 | 687,424 | 960 |
| launcher (snap, after the first frames) | 27,321 | 7 | 4,192,532 | 722,736 | 35,312 |

**T-Deck: the shelf scan again on the live console** (`scan`: `moy_carts.scan(root, src=False)`, result held, collect before and after): 87 carts, **1,539,232 B live**, 12,621 ms. String bytes by field: sprites 540,214, map 262,482, images 51,854, flags 33,280, scenes 14,839, palette 7,296, edit 3,176, path 2,735. Heaviest carts (string bytes): Bench Lua 37,025, Bench 37,019, ruby eyes BY pAPER sKULL 34,473, bunnysurvivor 9 34,469, petal quest 1.2 34,468, crimson night 34,467, pico off road 34,465, jet pig 34,463. The slimmed catalogue the console keeps holds 50,691 string bytes.


**T-Deck: launcher** (`launcher`, on the console the protocol's last after-boot left (session, Doom refused)): `_launcher_items` 880 µs + `Launcher(...)` 571 µs for 82 items. Exit to launcher from Star Catcher, 3 runs: `ws.exit()` 243, 238, 238 ms; launcher frame drawn by 441, 391, 435 ms after the call (host-polled over serial: an upper bound).

- T-Deck, launcher: 10 PERF lines (~20 s, diag on), gc= -, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0; fps 0/61, 0/61, 0/61, 0/61, 0/61, 0/61, 0/61, 0/61, 0/61, 0/61
- T-Deck, Star Catcher: 10 PERF lines (~20 s, diag on), gc= -, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0; fps 61/61, 62/62, 62/62, 62/62, 62/62, 62/62, 62/62, 62/62, 62/62, 62/62
- T-Deck, Brick Siege Lua: 9 PERF lines (~20 s, diag on), gc= -, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0; fps 56/56, 53/53, 57/57, 57/57, 56/56, 57/57, 56/56, 56/56, 54/54

**T-Deck: internal SRAM with WiFi AND BLE up** (`sram` on a fresh boot: `wifi_hold` + autoconnect, `ble_keyboard.start()`, 15 s): before 119,951/77,824/115,851 / 112,235/77,824/108,135; after: internal 21,803/13,824/21,043, internal-DMA 14,103/13,824/13,507 (free/largest/low-water); WiFi connected (`ws.wifi.status()` read by hand: True, the AP's address), BLE ['started', None].


**T-Deck: launcher** (`launcher`, fresh boot): `_launcher_items` 1,013 µs + `Launcher(...)` 527 µs for 82 items. Exit to launcher from Star Catcher, 3 runs: `ws.exit()` 206, 208, 206 ms; launcher frame drawn by 393, 349, 378 ms after the call (host-polled over serial: an upper bound).


**T-Deck: the cut** (`cut-boot`, fresh boot: each `ws` attribute set to None, then every module's globals cleared, a collect after each): start 717,632 B live; the 192 `ws` drops together -25,920 B; the 117 module drops 214,544 B; **529,008 B still live** after both. Per-area live at start [63936, 63776, 111904, 200608, 47936, 98800, 130672], at the end [29840, 34720, 85024, 108688, 47872, 98128, 125264]. Module drops over 1 KB:

| module | freed B |
|---|---|
| moycore_glue | 95,728 |
| blocks | 17,632 |
| console | 12,928 |
| lua_ext | 12,016 |
| editors_sheet | 9,376 |
| ui | 6,736 |
| cart_index | 5,040 |
| moy_carts | 4,512 |
| skin | 3,552 |
| chrome | 3,392 |
| device_canvas | 2,656 |
| paint_layer | 2,400 |
| moy_sync | 2,384 |
| player | 2,384 |
| editors_block | 2,032 |
| moybyte_diag | 1,936 |
| perf_line | 1,808 |
| music_editor_ui | 1,568 |
| moy_files | 1,440 |
| map_editor_ui | 1,344 |
| scene_editor_ui | 1,312 |
| cover_png | 1,232 |
| moy_file_ops | 1,216 |
| block_editor_ui | 1,104 |
| moy_qr | 1,088 |
| text_modes | 1,040 |

**Guition S3: the boot armed `live`** (a collect at every mark, so each row's `live` is what that step keeps; the collects move the timings and the requests; the six areas added are the lite boots'): growths 135 ms / 296 / 65,664; 349 ms / 296 / 131,168; 1139 ms / 65,536 / 262,160; 2801 ms / 4,864 / 524,096; 4907 ms / 12,288 / 1,048,032; 11847 ms / 76,800 / 2,095,904

| step | t ms | areas | held B | live B | Δ live B |
|---|---|---|---|---|---|
| census | 49 | 1 | 65,536 | 2,144 |  |
| imports | 472 | 3 | 262,360 | 165,456 | 163,312 |
| panel | 699 | 3 | 262,360 | 179,072 | 13,616 |
| spine | 769 | 3 | 262,360 | 181,744 | 2,672 |
| splash | 846 | 3 | 262,360 | 201,904 | 20,160 |
| inputs | 888 | 3 | 262,360 | 203,568 | 1,664 |
| stage rd-entry | 1,016 | 3 | 262,360 | 208,912 | 5,344 |
| stage seeded | 2,037 | 4 | 524,508 | 318,704 | 109,792 |
| stage carts | 10,652 | 6 | 2,096,632 | 1,852,528 | 1,533,824 |
| store | 11,068 | 6 | 2,096,632 | 1,852,448 | -80 |
| workstation | 12,101 | 7 | 4,192,528 | 1,987,520 | 135,072 |
| stage console | 12,600 | 7 | 4,192,528 | 1,988,176 | 656 |
| runtimes | 13,097 | 7 | 4,192,528 | 1,988,368 | 192 |
| wired | 14,695 | 7 | 4,192,528 | 661,824 | -1,326,544 |
| link | 14,999 | 7 | 4,192,528 | 664,208 | 2,384 |
| ota | 15,303 | 7 | 4,192,528 | 669,584 | 5,376 |
| webhost | 15,635 | 7 | 4,192,528 | 676,240 | 6,656 |
| services | 15,936 | 7 | 4,192,528 | 676,640 | 400 |
| keyboard | 16,293 | 7 | 4,192,528 | 677,808 | 1,168 |
| dev channel | 16,816 | 7 | 4,192,528 | 680,272 | 2,464 |
| ota check | 17,306 | 7 | 4,192,528 | 680,624 | 352 |
| stage desktop-up | 17,618 | 7 | 4,192,528 | 681,168 | 544 |
| frames | 17,930 | 7 | 4,192,528 | 681,264 | 96 |
| spine done | 18,235 | 7 | 4,192,528 | 682,224 | 960 |
| launcher (snap, after the first frames) | 21,123 | 7 | 4,192,528 | 736,672 | 54,448 |

**Guition S3: internal SRAM with WiFi AND BLE up** (`sram` on a fresh boot: `wifi_hold` + autoconnect, `ble_keyboard.start()`, 15 s): before 93,615/53,248/89,627 / 85,899/53,248/81,911; after: internal 47,283/31,744/46,707, internal-DMA 39,567/31,744/38,991 (free/largest/low-water); WiFi [True, 'Jovicic_RPT', '192.168.1.23'], BLE ['started', None].


**Guition S3: the shelf scan again on the live console** (`scan`: `moy_carts.scan(root, src=False)`, result held, collect before and after): 84 carts, **1,533,904 B live**, 7,501 ms. String bytes by field: sprites 540,214, map 262,482, images 53,717, flags 33,280, scenes 14,839, palette 6,144, edit 3,176, path 1,981. Heaviest carts (string bytes): Bench Lua 37,017, Bench 37,011, ruby eyes BY pAPER sKULL 34,465, bunnysurvivor 9 34,461, petal quest 1.2 34,460, crimson night 34,459, pico off road 34,457, jet pig 34,455. The slimmed catalogue the console keeps holds 48,675 string bytes.

- Guition S3, launcher: 10 PERF lines (~20 s, diag on), gc= -, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0; fps 0/63, 0/62, 0/62, 0/62, 0/62, 0/62, 0/62, 0/62, 0/62, 0/62
- Guition S3, Star Catcher: 10 PERF lines (~20 s, diag on), gc= -, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0; fps 62/62, 63/63, 62/62, 63/63, 62/62, 63/63, 63/63, 63/63, 63/63, 63/63
- Guition S3, Brick Siege Lua: 10 PERF lines (~20 s, diag on), gc= -, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0, 0/0/0; fps 54/54, 53/53, 54/54, 54/54, 54/54, 53/53, 54/54, 54/54, 54/54, 55/55

**Guition S3: launcher** (`launcher`, fresh boot): `_launcher_items` 1,017 µs + `Launcher(...)` 540 µs for 79 items. Exit to launcher from Star Catcher, 3 runs: `ws.exit()` 197, 197, 197 ms; launcher frame drawn by 292, 239, 240 ms after the call (host-polled over serial: an upper bound).

### nikola-j — 2026-10-05

## Sprint 0: MicroPython v1.28.0 → v1.29.0 upgrade rehearsal (build only)

What a tag bump costs each lifecycle, and what it costs our other MicroPython patches. Branch `kernel-spike-v129` (from `kernel-spike`, not merged): `3ccbfea5` (board), `efdf486a` (lifecycles), `486f8437` (guard). No board was used.

**Toolchain.** `v1.29.0` exists upstream (`0fd6c573`). It still supports our ESP-IDF v5.5.1 (supported: v5.3–v5.4.2, v5.5.1, v5.5.4), so the IDF stayed where it is. Upstream now recommends v5.5.2 and its S3 lockfile is pinned to it. On 5.5.1 the build prints a CMake warning ("Component lockfile contents have changed") and carries on. Managed `mdns` moves from 1.1.0 to 1.3.2. Bumping the IDF to 5.5.2 would be extra work: re-apply our three IDF patches (`psram_retune`, `p4_dsi_underrun`, `esp_lcd_tx_color_noacquire`) to the shared checkout the P4 build owns. It would also turn `MICROPY_HW_ESP_NEW_I2C_DRIVER` on by default (`ESP_IDF_VERSION >= 5.5.2`), which changes how `machine.I2C` and the kernel's own `i2c_master` on I2C0 share I2C. I did not attempt it.

### 1. What upstream changed where the variants touch it

`git diff v1.28.0 v1.29.0 -- ports/esp32/main.c` changes three things:

- **`mp_task` teardown, CSI added:** `#if MICROPY_PY_NETWORK_WLAN_CSI / wifi_csi_deinit(); / #endif` now runs before `machine_uart_deinit_all()`, and its include sits right after `modnetwork.h`.
- **`mp_task` teardown, timer deinit removed:** `machine_timer_deinit_all()` is gone, along with its declaration in `modmachine.h`. `machine_timer.c` was rewritten on gptimer/esp_timer, and a timer is now released **only by its finaliser** (`__del__` → `gptimer_del_timer`/`esp_timer_delete`), which runs **inside `gc_sweep_all`**. In other words, a teardown step moved into the sweep. §4.4's order exists to keep things out of the sweep: the whole deinit list runs before it.
- **Outside `mp_task`:** a new `__wrap_esp_efuse_rtc_calib_get_ver`. Both variants still compile `main.c`, so it reaches both.

The prelude, `app_main` and `platform_mbedtls_time` are unchanged. No init step was added, removed or reordered in `mp_task`; the changes are all in the teardown, which is the embed's known blind spot.

Elsewhere, checked against what the variants call or depend on:

- **`py/gc.c` / `py/mpstate.h`:** split-heap `area_pool_min/max` are new in `MP_STATE_MEM`. `gc_init`/`gc_setup_area` set them, and both lifecycles call `gc_init` at every start, so they are reset each time. `gc_collect_start`'s root range (`thread.dict_locals` … `vm.qstr_last_chunk`) is unchanged, so `kstop_vm_zero_roots` still zeroes exactly what the GC scans.
- **`py/runtime.c` `mp_init`:** gains only `mp_verbose_flag` under `MICROPY_DEBUG_PRINTERS`. `shared/runtime/pyexec.c` changed only in REPL code.
- **`modespnow.c` `espnow_deinit`:** now resets `recv_cb`/`recv_cb_arg`.
- **`mphalport.h`:** `mp_hal_ticks_us` is now `static inline`. Our callers compile unchanged.
- **Unchanged:** `mpthreadport.c`, `usb_serial_jtag.c`, `uart.c`, `usb.c`, `readline.c`, `esp32_pcnt.c`, `machine_pwm.c`, `machine_i2s.c`, `modsocket.c`. So the RX wake-handle swap and the thread init/deinit are unaffected.
- **`machine_pin.c`:** only `repr` and ESP32-H2 changes. The `machine_pin_irq_handler` root array that `kstop_vm_py_pins_remove` walks is unchanged.

### 2. Fork at v1.29.0

- **Unchanged patch, `--fuzz=0`: FAILS, 1 of 5 hunks.** The failing hunk is #1, the `#include "kstop.h"` hunk, because the CSI include changed its trailing context. Hunks 2–5 (the `mp_task` rewrite) **applied at offsets 3–4**. The failure is incidental: if upstream had put that include anywhere else, the patch would have applied cleanly.
- **What the fork would have inherited silently:** the CSI deinit, in the right place (correct). It would also have inherited the timer change: no timer stopped before the sweep, against §4.4's order. Nothing in the fork's hunks touches either line, so `--fuzz=0` cannot see them.
- **Rebased:** the include hunk re-anchored, and one added line, `kstop_vm_timers_stop();`, where `machine_timer_deinit_all()` used to run (after the UARTs). The patch file changes by 26 lines, almost all `@@` offsets.
- **Size:** after the patch, the fork's `main.c` diff is 26+/36− (25+/36− at v1.28.0).

### 3. Embed at v1.29.0

- **Unchanged: does NOT build.** `kstop_embed.c:153: error: implicit declaration of function 'machine_timer_deinit_all'`. That is the only error.
- **Compared line by line with v1.29.0's `mp_task`:** the copied prelude and `app_main` are identical. The copied teardown misses `wifi_csi_deinit()`. That miss compiles, so it would only have been found by looking. It is inert on this board (`CONFIG_ESP_WIFI_CSI_ENABLED` is not set), but it is still a miss.
- **What would have been missed without looking:** the obvious fix for the compile error is to delete the call. That compiles too, and leaves every timer live through the deinit list and into the sweep.
- **Changed:** `kstop_embed.c` +9/−2 (the CSI include and deinit, `kstop_vm_timers_stop()` in place of the removed call, the "copied at v1.29.0" header).

**Shared by both:** `kstop_vm_timers_stop()` in `kstop_kernel.c` (+14) and `kstop.h` (+4). It walks `MP_STATE_PORT(machine_timer_obj_head)` and calls `machine_timer_deinit` on each timer under `nlr_push`, before the sweep; the finaliser still frees them. The sprint-0 payload opens no `machine.Timer`, so neither the v1.28.0 runs nor this code have exercised timers on glass.

**Scoreboard for this bump:**

| | loud failure | silent miss found by reading | would-be-silent wrong fix | lines changed |
|---|---|---|---|---|
| embed | compile error (removed fn) | CSI deinit not copied | delete the call → timers into the sweep | +9/−2 in the copy |
| fork | `--fuzz=0` on the **include** hunk only (luck) | none: it inherits upstream's list | timers into the sweep (inherited, no hunk sees it) | 1 hunk re-anchored, +1 line |
| both | | | | +18 shared (timer stop) |

### 4. Our other MicroPython patches at v1.29.0 (the Guition S3 ladder)

| step | target | v1.29.0 | note |
|---|---|---|---|
| `moybyte_patch_repr_c` (guarded sed) | `mpconfigport.h` | applies as-is | |
| `moybyte_patch_map_cache_for_repr_c` (guarded sed) | `py/map.c` | applies as-is | file unchanged upstream |
| `moybyte_patch_gc_run_hints` (`tools/patch_gc_run_hints.py`) | `py/gc.c`, `py/mpstate.h` | applies as-is; output identical to v1.28.0 | gc.c changed 60 lines (split-heap pointer fast path, `gc_info_fast`), none in `gc_alloc`/`gc_free`/`gc_realloc`; no interaction |
| `moybyte_patch_gc_split_reserve` (guarded sed) | `gccollect.c` | applies as-is | unchanged upstream |
| `moybyte_patch_native_code_free` (`patches/esp32_native_code_free.patch`, default fuzz) | `main.c`, `mpconfigport.h` | applies at offsets (3/4 and 43 lines, no fuzz) | placement checked: same `#else` block, same two definitions |
| `moybyte_patch_espnow_ring_race` (`patches/esp32_espnow_ring_race.patch`) | `modespnow.c` | **FAILS loudly** (1/1 hunk) | upstream now checks the message against the caller's buffer (ESP-NOW v2, up to 1470 B) and `ringbuf_reset`s on a buffer error. `recv_cb` still writes a record in three puts, so the race stands. **Fix 1:** rebased, keeping upstream's reset |
| `moybyte_patch_usj_rx_init` (`tools/patch_usj_rx_init.py`) | `usb_serial_jtag.c` | applies as-is | unchanged upstream |
| `moybyte_patch_psram_retune` | ESP-IDF | n/a | IDF not bumped |
| `moybyte_patch_sdcard_runs` (`tools/patch_sdcard_runs.py`) | `machine_sdcard.c` | applies; output identical | **worth a look:** upstream rewrote around it (113 lines). `readblocks`/`writeblocks` now return `0`/`-EIO`, not a bool; our call-site swap inherits that. `SDCard` moved to extmod's machine table under `MICROPY_PY_MACHINE_SDCARD`, so the board's `MICROPY_HW_ENABLE_SDCARD (1)` now does nothing (no effect here). The S3 has two SD SPI buses, so the new single-bus CS default doesn't apply |
| board fragment list | `mpconfigboard.cmake` | **FAILS loudly at configure** | `boards/sdkconfig.spiram_sx` no longer exists; its S3 half is `sdkconfig.spiram_quad`, without the S2 pin lines and `SPIRAM_TYPE_AUTO`. **Fix 2:** one line |

**The size of a tag bump today, independent of the kernel:** for this board, 2 fixes plus the tag (1 line). All failures were loud; I found no patch that applied but was wrong. The MicroPython footprint is the same at both tags: 9 files, +133/−12. One new unknown-Kconfig warning appears (`BT_NIMBLE_STATIC_TO_DYNAMIC`, an IDF 5.5.2 option; harmless on 5.5.1).

**The other boards (not built).** I applied their MicroPython-side steps to a scratch v1.29.0 checkout. `stdin_ring`, `lfs_sizes`, `p4_ble_hid_fastpath`, `esp_hosted_bump` and `moybyte_idf_component esp_lcd`/`esp_driver_ppa` all apply. The T-Deck and the Zero also list `sdkconfig.spiram_sx` and will fail the same way. Every board that takes the ESP-NOW patch needs the rebased one; on this branch they still pin v1.28.0, so that patch file no longer suits them.

**One more thing that bites a local bump.** `moybyte_clone_micropython` (and the kstop clone) skip when the directory exists. Bumping `MPY_TAG` on a warm `.build/` regenerates the sdkconfig (the stamp includes `MPY_TAG`) but keeps building the **old sources**. CI starts fresh and is fine. A local bump has to move `.build/micropython*` aside, which I did; the v1.28.0 trees are kept as `*-v1.28.0`.

### 5. Sizes (app image, `--no-web`, same worktree and inputs)

| image | v1.28.0 | v1.29.0 | Δ |
|---|---|---|---|
| normal console | 2,960,704 | 2,974,688 | +13,984 |
| embed | 2,978,064 | 2,992,224 | +14,160 |
| fork | 2,977,760 | 2,991,856 | +14,096 |

The v1.28.0 column was rebuilt from the branch tip. The normal image matches the sprint's 2,960,704 exactly; embed and fork differ from the earlier 2,978,000 / 2,977,680 by 64 and 80 bytes. The fork is smaller than the embed by 304 B at v1.28.0 and 368 B at v1.29.0. Headroom in the 5 MiB slot is still about 2.2 MB.

**A measurement trap I hit (not fixed).** After building the browser console, a `--no-web` rebuild kept the 808 KB web blob. The cause is the staged copy of `native/moy_web/moy_web_blob.gen.c`, an untracked file kept from an earlier generation. `copytree` copies it with its old mtime, `gen_web_blob.py` sees identical content and doesn't rewrite it, and make keeps the newer object. The normal image read 3,769,184 until I deleted that object.

### 6. The guard: `tools/mp_task_calls.py`

`check <checkout> <record>` reads `ports/esp32/main.c` **as committed at the checkout's HEAD** (the pinned tag, never the working file the build patches). For `app_main` (`MICROPY_ESP_IDF_ENTRY`), `mp_task` and `platform_mbedtls_time` it extracts the ordered list of calls, the `#if` gates around them, labels and `goto`s. Comments, strings, whitespace and argument text are ignored. It compares that list with `experiments/kernel_stop/mp_task_calls.txt` (recorded at v1.29.0, 92 entries) and exits 1 with a diff on any change. `record` rewrites the list after a review.

It runs first in the kstop build's `moybyte_build_and_collect`, for both variants. For the embed it is the only check. For the fork it complements `--fuzz=0`: it sees lines between the hunks. Whichever variant the owner picks, it stays the same step.

It fires on this bump (the v1.28.0 tree against the v1.29.0 record):

```
!! mp_task changed shape: the call list of the port's main.c at v1.28.0 is not
!! the one the VM lifecycle was reviewed against (v1.29.0). Bring the embed's
!! copied prelude/teardown or the fork's patch up to date, then re-record.
--- recorded at v1.29.0
+++ ports/esp32/main.c at v1.28.0
@@ -57,10 +57,8 @@
 call MP_STATE_PORT
 #endif
-#if MICROPY_PY_NETWORK_WLAN_CSI
-call wifi_csi_deinit
-#endif
 #if MICROPY_PY_MACHINE_UART
 call machine_uart_deinit_all
 #endif
+call machine_timer_deinit_all
 #if MICROPY_PY_ESP32_PCNT
 call esp32_pcnt_deinit_all
```

Both v1.29.0 kstop builds log `== mp_task call list at v1.29.0 matches the record (v1.29.0)`.

`tests/test_mp_task_calls.py` (10 tests) runs over the port's real `main.c` at both tags (`tests/fixtures/mp_task/`, verbatim). It checks that:
- the v1.28.0→v1.29.0 diff is exactly −`machine_timer_deinit_all` and +`wifi_csi_deinit` under its `#if`;
- the committed record equals v1.29.0's list;
- comments, strings and reformatting are not changes;
- an added, removed, moved or newly gated call is a change;
- `check` reads HEAD, not the patched working file;
- the CLI fails a bumped checkout.

`tools/preflight.sh` is green on the branch.

### Open

- An on-glass rerun of both variants at v1.29.0 (the 100-cycle gate), for when a Guition S3 is free. Add a `machine.Timer` row to the payload first, so `kstop_vm_timers_stop` and the finaliser path actually run.
- The tag bump for the T-Deck, Zero and both P4s: the rebased ESP-NOW patch, the spiram fragment rename for two of them, and their builds.
- IDF v5.5.2: not attempted (see Toolchain).
- Netplay over ESP-NOW at v1.29.0 (v2 lengths; upstream's reset on a buffer error) is not measured on glass.

### nikola-j — 2026-10-05

## Sprint 0 decisions (owner, 2026-10-05; dev 735d59c)

1. **Embed, not fork.** §4.4 has the case. The spike's runs of both variants and the MicroPython v1.29.0 rehearsal are above.
2. **`_LAYER_POOL` waits for sprint 3**, where the pool becomes kernel-owned. It is not fixed on its own.
3. **The return budget** is set when sprint 4 can measure a Python launcher's return. The owner leans to a native launcher.
4. **Frozen modules first on `sys.path`** on every console board, accepted. A `.py` on flash no longer overrides a frozen module.
5. **The open placements of §2.2.1** are answered when their sprint needs them.

**§11 applies to the boot peak.** §11 says: "If the boot peak or the retained memory is one fixable owner, fix it; the kernel then has to earn itself on its other grounds." The census names one owner for the boot peak: the shelf scan. It decodes every cart's sprites and map, then `slim_carts` drops about 1.32 MB of what it decoded. That transient fixes the S3 heap at 4.19 MB held, about 3.47 MB of it free, and costs 7.5–12.6 s of boot.

The fix lands now:

- The scan builds the slim catalogue directly. This is also the first step of the 1b carve.
- Frozen modules go first on `sys.path` (item 4 above).

Its before/after numbers will follow here. The kernel's case after it is the owner's to re-weigh, per §11.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

## Sprint 0 boot fixes: before and after on glass

Two commits on branch `boot-slim` over dev `9848aefe`, not pushed:

- **`ee7faeba` The shelf's scan reads the catalogue, never a cart whole.** `moy_carts.entry(path)` is a cart's manifest metadata, config, tile flags and scene names -- `load` without its `PAYLOADS` (scripts, sheet, map, sounds, images, blocks, scenes) -- read without opening a payload file; `catalogue(root)` is one entry per folder and is what the boot, rescan/new/dup/delete, the app role's `carts.scan`, the host and the web runner read. The launcher icon, the one thing the shelf took from a payload, comes from `icon_rows`: the icon's rows of `sprites.moygfx`, streamed off the top of the file only as far as the icon needs (`moy_store_base.icon_rows`, which `SpriteSheet.icon_from_hex` reads through too); `CartManager.slim` bakes it and drops the rows. `load(path)` is the whole cart, read at open as before. `tests/test_catalogue.py` pins that the shelf built from the catalogue equals, key for key and icon for icon, what `slim` makes of every seed, fixture and port cart loaded whole (plus blank, late-ink, spanning, off-sheet, short and CRLF sheets, scenes, a ported cart, a broken manifest).
- **`5bbab41f` Console boards import frozen modules first.** Each console board's `boot.py` moves `'.frozen'` ahead of `''` before anything else is imported; a `.py` on the flash no longer overrides a frozen module of the same name. The Zero keeps the default. `tests/test_board_toml.py` runs every console `boot.py` against the default path.

**The catalogue's interface** (the 1b carve's first step, §6): `catalogue(root) -> [entry]`, folder order; `entry(path) -> dict | None` -- the manifest fields, `cfg`, `flags`, `scene_names`, `broken` when the manifest will not parse, and `icon_rows` until the shelf takes it; `load(path) -> entry + PAYLOADS`; `PAYLOADS` names the difference. `scan(root)` remains for callers that want every cart whole (host tools, tests); nothing on a board's boot or shelf path calls it.

**How it was taken.** Per board and state, 3 fresh boots (`tools/mem_census.py`'s protocol, armed `lite`): the boot trace's marks give the scan (`seeded` → `carts`), the store step (`inputs` → `store`) and boot to the launcher (`spine done`, ms since the VM started); imports are the trace's import hook, top-level modules summed inclusive (it sees only what is imported after `mem_census` loads); then 10 s at the launcher, one snap (gc held and areas before a collect, live after; PSRAM free and largest) and one `heapcaps` line (the same gc figures to within the collect's noise); then Doom's fit -- the wasm runtime's `memory()` at the Player's fit check against `footprint()` = 2,905,822 B total / 1,814,176 B block (`main.esp32s3.f2.aot`, 695,269 B, the module the census measured). Median of 3; a range where they differ by more than 1 %.

**Bases.** The T-Deck and both P4s were measured on dev `735d59c` and on the same two patches over it (`8aa69629`, `39a6cf02`). The Guition S3 was measured on its card (`/sd/carts`, 84 carts, Doom on it) at `735d59c` only: from the next boot on, the card mounts on no image -- the old mount and `9848aefe`'s `card_store` both report `mount failed: OSError(16,)` (FatFS not-ready), which wants the card reseated or the board power-cycled, not something a serial port can do. So its three states were taken on the internal store it falls back to (`/moy/carts`, 45 carts once `9848aefe` seeded it), at `9848aefe`, `ee7faeba` and `5bbab41f`; the internal VFS cannot hold Doom, so the Guition S3's fit after the fix is not measured.

| board | state | carts | scan ms | store step ms | boot to launcher ms | imports ms (n) | gc held B / areas | gc live B | PSRAM free / largest B | Doom fit free / largest B | margin total / block B |
|---|---|---|---|---|---|---|---|---|---|---|---|
| T-Deck | dev 735d59c | 87 | 13,939 | 15,575 | 20,187 | 1,919 (146) | 4,192,720 / 7 | 718,016 | 3,559,340 / 3,538,944 | 3,525,012 / 3,473,408 | +619,190 / +1,659,232 (loads 3/3) |
| | + catalogue | 87 | 7,327 (7,258–7,427) | 8,920 (8,850–9,020) | 12,448 (12,378–12,546) | 1,920 (146) | 1,048,676 / 5 | 713,184 | 6,705,088 / 6,684,672 | 6,670,748 / 6,553,600 (1 boot); 5,622,168 / 5,505,024 (2 boots) | +3,764,926 / +4,739,424; +2,716,346 / +3,690,848 (loads 3/3) |
| | + frozen first | 87 | 7,277 (7,267–7,345) | 8,845 | 11,548 | 1,094 (146) | 1,048,676 / 5 | 713,136 | 6,705,088 / 6,684,672 | 6,670,748 / 6,553,600 (1 boot); 5,622,168 / 5,505,024 (2 boots) | +3,764,926 / +4,739,424; +2,716,346 / +3,690,848 (loads 3/3) |
| Guition S3 (card) | dev 735d59c | 84 | 8,634 (8,429–8,635) | 9,766 (9,357–9,766) | 13,539 (13,130–13,542) | 781 (141) | 4,192,528 / 7 | 731,568 | 2,930,956 / 2,883,584 | 2,930,956 / 2,883,584 | +25,134 / +1,069,408 (loads 3/3) |
| Guition S3 (internal store) | dev 9848aefe | 45 | 3,672 | 4,849 (4,641–4,850) | 7,614 | 786 (143) | 2,096,632 / 6 | 630,128 | 5,031,740 / 4,980,736 | - | - |
| | + catalogue | 45 | 2,196 | 3,368 | 5,638 | 789 (143) | 1,048,604 / 5 | 625,504 | 6,080,316 / 6,029,312 | - | - |
| | + frozen first | 45 | 2,196 | 3,364 | 5,379 | 524 (143) | 1,048,604 / 5 | 625,440 | 6,080,316 / 6,029,312 | - | - |
| Waveshare P4 | dev 735d59c | 44 | 1,583 | 2,110 | 6,324 | 184 (54) | 2,096,172 / 6 | 748,048 | 24,682,912 / 24,641,536 | - | - |
| | + catalogue | 44 | 921 | 1,445 | 5,287 | 184 (54) | 1,048,400 / 5 | 745,680 | 25,731,488 / 25,690,112 | - | - |
| | + frozen first | 44 | 920 | 1,437 | 5,284 | 132 (54) | 1,048,400 / 5 | 745,680 | 25,731,488 / 25,690,112 | - | - |
| Guition P4 | dev 735d59c | 44 | 2,129 | 3,378 | 18,976 | 188 (54) | 2,096,372 / 6 | 798,752 | 16,472,472 / 16,252,928 | - | - |
| | + catalogue | 44 | 1,267 | 2,514 | 18,058 | 189 (54) | 1,048,472 / 5 | 796,336 | 17,521,048 / 17,301,504 | - | - |
| | + frozen first | 44 | 1,268 | 2,510 | 17,596 | 136 (54) | 1,048,472 / 5 | 796,288 | 17,521,048 / 17,301,504 | - | - |

**What moved.**

- **The gc heap stops at five areas on every console board**: 1,048,676 B held on the T-Deck (was 4,192,720, seven areas), 1,048,604 on the Guition S3's internal store (was 2,096,632, six), 1,048,400 / 1,048,472 on the P4s (was 2,096,172 / 2,096,372, six). The census's "a scan whose peak fit in six areas would leave 2,096,628 B held" -- it fits in five. Live bytes at the launcher do not move beyond a few KB (the shelf it keeps is the same, which `tests/test_catalogue.py` pins), so held minus live on the T-Deck goes from ~3.47 MB to ~0.34 MB.
- **PSRAM free at the launcher rises by what the heap no longer holds**: T-Deck +3,145,748 B (3,559,340 → 6,705,088; largest 3,538,944 → 6,684,672); P4s and the Guition S3's internal-store boot +1,048,576 each (the S3 there grew six areas, not seven: 45 carts in flash, not 84 on a card).
- **The scan takes 52–60 % of its time**: T-Deck 13.9 → 7.3 s, P4 1.58 → 0.92 s, Guition P4 2.13 → 1.27 s, Guition S3 (internal, 45 carts) 3.67 → 2.20 s. The `wired` step (`slim`'s bake and collect) on the T-Deck 1,155 → 647 ms. Boot to the launcher: T-Deck 20.2 → 12.4 s after the catalogue, 11.5 s after both.
- **Frozen first**: the hooked imports on the T-Deck 1,919 → 1,094 ms (146 modules); the shell's own import block (the `imports` mark) ends at 776 ms instead of 1,451, and the spine starts at 1,260 instead of 1,983. Guition S3 786 → 524 ms (143 modules), boot to the launcher 5,638 → 5,379 ms; P4s 184 → 132 and 188 → 136 ms (54 modules), boot to the launcher by 3 and 462 ms.
- **Doom**: the T-Deck's fresh margin goes from +619,190 / +1,659,232 B to +2,716,346 / +3,690,848 at worst. On one boot of three per state the Player's fit check saw 6,670,748 / 6,553,600 free; on the other two the gc heap had grown a sixth area (1,048,092 B) between the launcher snap and the fit check, and it saw 5,622,168 / 5,505,024. All loaded. The Guition S3's fit on its card before the fix matches the census (+25,134 / +1,069,408, 3 of 3 loaded); after the fix it is not measured (above).

**Board passes** on `5bbab41f` (images built from the branch, `--skip-build`): T-Deck 42 passed / 1 skipped / 0 failed; Guition S3 44 / 2 / 0 (on its internal store); Waveshare P4 60 / 1 / 0; Guition P4 51 / 1 / 0. `tools/preflight.sh` green.

**Left for later.** The Guition S3's card: reseat it, then re-take its three states on the card and Doom's fit there. The catalogue keeps `flags` (the 512-tile flag text, 33,280 string bytes across the census's 87 carts) because `slim` kept it; nothing on the shelf reads it, so it could join `PAYLOADS`. The scripted-session ("after") protocol was not re-run; the retained-PSRAM findings above (`_LAYER_POOL`) are untouched by these commits.

### nikola-j — 2026-10-05

## Sprint 0 closed: the gate, its values, and what is still open (2026-10-05)

`docs/native_kernel_2026-09.md` (`7bae31f`, branch `kernel-s0` over dev `4d85b00`) now says what sprint 0 found. §1 and §11 carry the census, §6.1 holds the gate's values, and §10 question 8 holds the owner's scope choice.

### The gate

| item (§6, sprint 0) | evidence | result |
|---|---|---|
| Meters: the `heapcaps` word and PERF `gc=` | [meters](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5990692910) (`cbebe2c`) | **pass** |
| Complete placement (§2.2.1) | [placement](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5990385024) (`14a8059`) | **pass**. 27 open placements are answered when their sprint needs them ([decisions](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5995738778), item 5) |
| Stop inventory (§4.4) and the embed-vs-fork decision | [inventory](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5990530825) (`993b2c9`), [spike](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5994399605), [v1.29.0 rehearsal](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5994979747), [decisions](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5995738778) | **pass**: embed (owner, `735d59c`) |
| The census names the boot peak's owner | [census](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5994763141), item 1; [boot fixes](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-6000000514) | **pass**: the shelf scan, fixed in Python (`39b7186`, `4d85b00`) |
| The census names the T-Deck's retained memory | [census](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5994763141), item 3 | **pass**: `_LAYER_POOL`, 79 %. It waits for sprint 3 (owner). The Guition S3's unowned fold scratch was a leak, fixed in `8199005` |
| Doom's fit over ≥5 boots per S3 board | [census](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5994763141), item 4 (5 fresh + 5 after per board, before the fix); [boot fixes](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-6000000514) (T-Deck, 3 fresh after the fix) | **pass**. The Guition S3 on its card after the fix is open (below) |
| Launcher import and construction, both S3s | [census](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5994763141), item 5 | **pass** |
| 100 stop/start cycles, peripheral alive, `heap_caps` flat | [spike](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5994399605) | **pass**, both variants. The control runs fail flat, as they must |
| P4 repartition costed | [flash costing](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5990515777), [repartition](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5991126115) | **pass**: costed, then done (6 MiB slots, `f738797`, `f596ed5`) |
| Cart-available PSRAM threshold and the kernel's fixed share | this comment, doc §6.1 | **pass**: defined |
| Per-board headroom floors | this comment, doc §6.1 | **pass**: set |

### The values (doc §6.1) and how they were derived

**1. Cart-available PSRAM: at least 4 MiB free and a 3 MiB largest block.** These are read at the Player's fit check, as the worst of at least 5 boots, fresh and after the census's scripted session, on each S3 board.

- **Floor.** Doom's `footprint()` is 2,905,822 B total and 1,814,176 B block (`main.esp32s3.f2.aot`, 695,269 B).
- **Margin.** After the catalogue fix the heap boots to five areas (T-Deck: 1,048,676 B held), and its next growth adds an area of 1,048,092 B. That growth is the step by which the fit check's free PSRAM moved between boots: on 2 of the T-Deck's 3 boots it fell from 6,670,748 to 5,622,168 (Δ 1,048,580). Doom plus one such area is 3,954,398 / 2,862,752 B. Rounded up to whole MiB that is 4,194,304 / 3,145,728 B, a margin over Doom of 1,288,482 / 1,331,552 B.
- **Today's standing** (free / largest, B):

| board, state | figure | basis | against 4 MiB / 3 MiB |
|---|---|---|---|
| T-Deck, fresh, after the fix | 5,622,168 / 5,505,024 (worst of 3) | measured | **+1,427,864 / +2,359,296** |
| T-Deck, after a session, after the fix | ≈ 4,944,244 / 4,521,984 | ESTIMATED: worst fresh, minus the session's loss before the fix (677,924 / 983,040). This holds if the session grows no seventh area: six areas hold 2,096,768 B against ~973 K live after the session | ≈ +750 K / +1.38 M |
| Guition S3, fresh, on card, after the fix | ≈ 5,028,124 / 4,980,736 | ESTIMATED: before the fix (2,930,956) plus the two areas the catalogue stops growing (3,145,748), with a sixth area grown. The internal-store boot after the fix reads 6,080,316 / 6,029,312 at the launcher | ≈ +834 K / +1.84 M |
| Guition S3, after a session, after the fix | ≈ 4,346,132 / 3,866,624 | ESTIMATED: fresh, minus the session's loss before the fix (868,360) less the leaked fold scratch `8199005` releases (186,368). The block loses 1,114,112 | ≈ **+152 K** / +721 K |

Before the fix both boards missed it after a session: T-Deck 2,881,816 / 2,555,904, Guition 2,062,992 / 1,769,472. The tightest estimate is the Guition after a session. `_LAYER_POOL`'s 384,000 B is its largest owner, and sprint 3's bound (below) is what pays for it.

**2. The kernel's fixed share.**

- **PSRAM: at most 1 MiB** held by native code at the fit check, on each S3 board.
  - Today's C side at the fresh fit check (census, "Derived for the gate"):
    - T-Deck: panel 311,304 + audio 34,336 + other C 19,267 = **364,907 B**.
    - Guition S3: panel 622,852 + other C 19,506 + its game canvas 153,600 = **795,958 B**.
  - The cap leaves 683,669 B on the T-Deck and 252,618 B on the Guition S3. On the Guition that is one pooled 320×240 RGB565 layer (153,600) plus ~99 KB for the kernel's tables, so it bounds the pool sprint 3 makes the kernel's.
  - 8 MiB − 4 MiB (threshold) − 1 MiB (share) = **3 MiB for the Python heap and Python's off-heap buffers** while the VM runs. Today that is 1–2 MiB held on the T-Deck after the fix, plus its launcher-time registry of 305,765 B.
  - The spike's kernel with the VM down held 733,176 B of PSRAM (8,388,608 − 7,655,432, embed, point A), inside the cap.
- **Internal SRAM: at most 4 KiB net with the VM running, nothing net with it stopped.** This is measured against the census baseline (item 6: fresh boot, WiFi and BLE up, 15 s; free / largest / low-water):
  - T-Deck internal 21,803 / 13,824 / 21,043; DMA-capable 14,103 / 13,824 / **13,507** (the tightest figure on either board).
  - Guition internal 47,283 / 31,744 / 46,707; DMA-capable 39,567 / 31,744 / 38,991.

  4 KiB keeps the T-Deck's DMA-capable low-water at ≥ 9,411 B. It is twice the wasm engine's idle budget (`WASM_IDLE_FREE_COST_MAX`, 2,048 B, `tests/on_glass.py`). With the VM stopped, the embed returns the VM task's stack and TCB: 16,744 B in the spike (embed vs fork at point A), which more than pays it.

**3. Headroom floors** (OTA-slot headroom as `build.sh` prints it, with the browser console baked in, at every sprint's gate):

| image | today (B) | floor | left for the kernel (B) | why |
|---|---|---|---|---|
| Waveshare P4 | 2,290,176 | 1 MiB | 1,241,600 | the 6 MiB slots were cut for the kernel. About half stays with it, so the store never pays for a second table change |
| Guition P4 | 2,262,608 | 1 MiB | 1,214,032 | the same |
| T-Deck | 1,440,816 | 512 KiB | 916,528 | no table change is planned. The floor keeps the #168 warning (200 KB) more than twice over |
| Guition S3 | 1,473,696 | 512 KiB | 949,408 | the same |
| Zero | 366,176 | 256 KiB | 104,032 | the kernel reaches it only through the web bundle. A gate that would cross the floor first takes the bundle off the Zero's image or re-tables the Zero |

- The "today" column comes from [the costing](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5990515777) (`14a8059`) and [the repartition](https://github.com/moybyte-org/moybyte/issues/224#issuecomment-5991126115) (`f596ed5`). The S3s' exFAT builds (`55f9668`, `9848aefe`) have moved them since. A gate reads what its build prints.
- **Against §7.** §7 puts the `runtime/` share (~18,500 lines) at +0.15–0.5 MB net. Scaled to the ~48,000-line OS side, that is +0.4–1.3 MB, before the kernel's own wasm build in the bundle (sprint 1a item 4 measures it).
  - The P4s' margin (~1.2 MB) covers all of that range except its top.
  - The S3s' margin covers the `runtime/` share's high end, but not the whole OS side's. The floor is where they trim or re-table, while there are still no users.
  - The Zero fell 359,024 B in five weeks (725,200 → 366,176), most of it the bundle. It is the first image to meet its floor.

**4. The heap after boot** (sprint 1b's gate, previously "the census's threshold of live"). The GC heap at the launcher after boot holds at most the five areas the catalogue's boot leaves: 1,048,676 B on the T-Deck, 1,048,604 on the Guition S3 (internal store), 1,048,400 on the Waveshare P4 and 1,048,472 on the Guition P4.

**The Guition S3** takes the same values. They were derived without its on-card figures after the fix, and are re-derived when those land.

### What is still open

- **The Guition S3 on its card after the fix**: 3 fresh boots and an after-session run, with Doom's fit. The card mounts again (replugged 2026-10-05). The store root is now `/sd/moybyte/carts` (`9848aefe`), which holds the 45 seeds. Doom and the 39 other census carts are still in the old `/sd/carts`, so a re-take comparable with the census's 84-cart row first needs them in the new root. That move was not made in this phase. Until then, the Guition rows above are estimates.
- **The after-session protocol after the fix**, on both S3 boards. It was not re-run, so the after-session rows above are estimates.
- **The v1.29.0 on-glass rerun** of the stop spike (both lifecycles, 100 cycles), with a `machine.Timer` in the payload so that `kstop_vm_timers_stop` and the finaliser path run.
- **A T-Deck run of the stop spike** (the input poller and the shared bus), before sprint 4 relies on stops.
- **`tools/esp32_build_lib.sh`'s "never gives an area back"** (doc §8), fixed in the next change that touches the file.
- **§10's open questions:**
  1. the return budget (set when sprint 4 can measure a Python launcher's return);
  3. the Lua superset rulings (sprint 4);
  5. whether the P4 desk ever stops its VM;
  6. one text path (sprint 6);
  7. the open placements (each before its sprint);
  8. **the scope after sprint 4** (owner, 2026-10-05): sprints 1b–4 run as planned. Before sprint 5 starts, the owner chooses between the full plan and a narrowed plan. In the narrowed plan, sprint 5 is limited to the `open()`-after-stop contract, the wasm app ABI and sprints 6–7 wait until wasm apps need them, and only the cart path runs VM-free.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

## Guition S3 on its card after the catalogue fix: 3 fresh boots, 3 after the scripted session

Board `guition_s3` (`/dev/ttyACM3`), dev's image as flashed (nothing reflashed, nothing on the card touched; `card_store.STATUS` 'mounted'). Store root `/sd/moybyte/carts`: **46** `.moy` entries on the card and 46 in `ws.carts.all` (Doom among them, `runtime` wasm). Protocol: `tools/mem_census.py guition_s3 fresh` x3, then `after` x3 (the census's scripted session: Star Catcher, Sky Run, Hop Quest, Lua bench, Artwork, Files, Calc, Settings, Editor, Brick Siege). Not armed (`/mem_census` absent). Snap fields are [total, free, largest, low-water]. The board ended at its launcher with no cart.

**Doom loads on all 6 boots** (`ran` true, no error, no notice). Its `footprint()` is 2,905,822 B total / 1,814,176 B block, the same as the census's.

**At the Player's fit check** (the compiled runtime's `memory()` as the Player asked it), free / largest B:

| boot | state | free | largest | vs 4 MiB (4,194,304) | vs 3 MiB (3,145,728) | Doom margin total / block |
|---|---|---|---|---|---|---|
| fresh 1 | launcher | 6,080,316 | 6,029,312 | +1,886,012 | +2,883,584 | +3,174,494 / +4,215,136 |
| fresh 2 | launcher | 6,080,320 | 6,029,312 | +1,886,016 | +2,883,584 | +3,174,498 / +4,215,136 |
| fresh 3 | launcher | 6,080,316 | 6,029,312 | +1,886,012 | +2,883,584 | +3,174,494 / +4,215,136 |
| after 1 | after the session | 4,228,928 | 4,194,304 | +34,624 | +1,048,576 | +1,323,106 / +2,380,128 |
| after 2 | after the session | 4,228,928 | 4,194,304 | +34,624 | +1,048,576 | +1,323,106 / +2,380,128 |
| after 3 | after the session | 4,228,928 | 4,194,304 | +34,624 | +1,048,576 | +1,323,106 / +2,380,128 |

**Worst of the boots: 4,228,928 free / 4,194,304 largest (after the session). Against §6.1's threshold (at least 4 MiB free and a 3 MiB largest block): PASS on all six boots**, by +34,624 B free and +1,048,576 B block at the tightest. Against the estimates in the sprint 0 close-out: fresh 6,080,316 / 6,029,312 is +1,052,192 / +1,048,576 above the estimate (5,028,124 / 4,980,736: the sixth area is not grown at the fit check); after the session 4,228,928 / 4,194,304 is −117,204 / +327,680 against the estimate (4,346,132 / 3,866,624).

**GC heap and PSRAM at the launcher** (fresh boots, the snap taken ~18.3 s after boot; the trace's `growths` identical on all three: 65,664, 131,168, 262,160, 524,096):

| boot | held B | live B | areas | PSRAM total / free / largest / low-water | internal free / largest / low-water | DMA free / largest / low-water |
|---|---|---|---|---|---|---|
| fresh 1 | 1,048,604 | 624,352 | 5 | 8,388,608 / 6,080,316 / 6,029,312 / 6,080,132 | 92,991 / 51,200 / 89,051 | 85,275 / 51,200 / 81,335 |
| fresh 2 | 1,048,604 | 622,144 | 5 | 8,388,608 / 6,080,320 / 6,029,312 / 6,080,136 | 92,991 / 51,200 / 89,051 | 85,275 / 51,200 / 81,335 |
| fresh 3 | 1,048,604 | 624,464 | 5 | 8,388,608 / 6,080,316 / 6,029,312 / 6,080,132 | 92,991 / 51,200 / 89,051 | 85,275 / 51,200 / 81,335 |

Off-heap registry at the launcher: 25 buffers, 618,738 B, no unowned, pool empty (all three, and the 3 `after` boots' own fresh snaps: identical).

**After the scripted session** (snap just before the fit check; the three boots agree to the byte except live bytes):

| boot | held B | live B | areas | PSRAM free / largest / low-water | internal free / largest / low-water |
|---|---|---|---|---|---|
| after 1 | 2,096,632 | 835,968 | 6 | 4,228,928 / 4,194,304 / 4,227,096 | 36,931 / 31,744 / 36,431 |
| after 2 | 2,096,632 | 835,984 | 6 | 4,228,928 / 4,194,304 / 4,227,096 | 36,891 / 31,744 / 36,379 |
| after 3 | 2,096,632 | 835,984 | 6 | 4,228,928 / 4,194,304 / 4,227,096 | 36,931 / 31,744 / 36,431 |

The session's loss: 1,851,388 B free, 1,835,008 B largest block (6,080,316 to 4,228,928). Free PSRAM after each step (identical on the three boots): Star Catcher 5,926,712; Sky Run 5,542,708; Hop Quest 5,389,104; Lua bench 5,389,104; Artwork 5,354,540; Files, Calc 5,354,540; Settings 5,319,976; Editor 5,285,412; **Brick Siege 4,228,928** (the GC heap's sixth area, 1,048,028 B held; the largest block falls 5,242,880 to 4,194,304). Off-heap registry after the session: 31 buffers, 1,413,618 B, no unowned, pool {153,600: 1, 384,000: 1}.

With Doom loaded (post-fit snap): PSRAM low-water 3,328,736 B on a fresh boot, 1,477,348 B after the session.

Raw JSONL per boot: `gs3.{fresh,after}{1,2,3}.jsonl` from `tools/mem_census.py` (session scratchpad, not kept).

### nikola-j — 2026-10-05

## Sprint 1b: the carve landed (dev 5c0e19e, c2903da, 32ece56)

**Splits along the 1b line.**

- `runtime/moyimg.py` takes the codec and `text_sig` out of `moy_image.py`.
- `runtime/project_store.py` holds `ProjectStore`: the data, the builders, the journal and the `commit_*` verbs. `Project(ProjectStore)` keeps the op histories and the CONFIG undo.
- `runtime/boot_carts.py` holds `BootCarts`, a mixin that `DeviceBoot` takes.

**The interface** is `runtime/moy_catalogue.py`. Carts are named by handle (§4.3).

- `catalogue(root)` returns one entry per cart, each carrying `"h"`. A rescan keeps a folder's handle and releases the rows it no longer finds.
- The other calls: `entry` / `load` / `path` / `valid(h)`, `handle(path)`, `create`, `new`, `duplicate(h)`, `delete(h)`, and the boot's `ensure_dirs` / `seed_any` / `embedded_floor`.
- Errors:
  - `StaleHandle` (a `ValueError`) for a dead or forged handle, raised before the card is touched;
  - `TypeError` for a non-int;
  - `OSError(ENOSPC)` when the index is full.
- Every production caller goes through it, and a test fails any caller that goes around it.
- Writes to a cart's files stay keyed by path.

**The 1a component** is `runtime/moy_index.py`, the handle table: a 12-bit slot plus a generation, never 0, always below 2**30, lowest free slot first.

- It is about 80 lines, with no I/O, no parser and no VFS, and every call that names a cart checks against it.
- `tests/test_moy_index.py` runs every test over a `BINDINGS` table. The spike's Rust and C builds join that table.
- The store trace in `tests/test_semantic_traces.py` pins the log verbatim on CPython, unix MicroPython and the 32-bit board model.

**Board pass** (the carve's tree):

| board | passed | skipped | failed |
|---|---|---|---|
| tdeck | 42 | 1 | 0 |
| guition_s3 | 44 | 2 | 0 |
| p4 | 60 | 1 | 0 |
| guition_p4 | 50 | 1 | 1 |

The Guition P4's failure is `test_the_pointer_is_the_gsl3680`: the touch firmware uploads, but the controller never reports running. The dev-tip image fails the same way on that board, so the board's state is the suspect, not the carve.

**What resisted the line:**

- `project_store`'s commit still asks the block compiler and Storybook's deck compiler whether a cart has graduated. Both are apps.
- The builders produce Python objects.
- The commits write the shell's save status and achievements.
- The cover cache, seed, journal and save verbs stay keyed by path.
- The index holds one store root at a time.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-05

**Sprint 1a, the language spike: the Rust toolchain probe (2026-10-05).** Can Rust build a `no_std` C-ABI static library for every target we ship, and link it into the real build? Yes, for all four target families, each with a workaround or a caveat. Nothing was flashed; no product file changed. Everything is reproducible from `experiments/rust_probe/` (commit `3ed842e2` on branch `rust-probe`, unpushed; the README has the exact commands). The probe crate exports `int moy_rs_probe(int)` plus a 64-bit divide, an f32 op, a 32-bit atomic, an unaligned load, a checked index and (behind a feature) a deliberate out-of-bounds read. Profile: `panic = "abort"`, `opt-level = "s"`, `lto`, `codegen-units = 1`. A usermod (`moy_rsprobe`) calls every export.

## Verdict per target

| target | Rust target / toolchain | links into the real build | runs |
|---|---|---|---|
| T-Deck, Guition S3, Zero (Xtensa) | `xtensa-esp32s3-none-elf`, Espressif fork, `-Zbuild-std=core` | **works with a workaround** (all three boards' own `build.sh`) | not flashed |
| Waveshare P4, Guition P4 (RISC-V) | `riscv32imafc-unknown-none-elf`, upstream stable, prebuilt core | **works with the same workaround** (both boards) | not flashed |
| Browser | `wasm32-unknown-emscripten`, upstream stable | **works with the same workaround** (the web runner's own make line) | yes, emsdk's node |
| Host x86_64 + i686 | `*-unknown-linux-gnu`, upstream stable | **works with the workaround + one stub** (`make unix-micropython`'s 64-bit and REPR_C 32-bit builds; cdylib through ctypes) | yes, both |

**The workaround** is dropping `compiler_builtins` from the staticlib (`drop_builtins.sh`, one `ar d`). It is not cosmetic, see finding 1.

## Versions

- Upstream: rustc/cargo 1.97.1 (8bab26f4f 2026-07-14), LLVM 22.1.6. Nightly (Miri, sanitizers): 1.101.0-nightly (282215592 2026-10-04).
- Espressif fork, installed by `espup` v0.17.1: rustc 1.97.0-nightly (8ea53bcd7 2026-07-08, "1.97.0.0"), **LLVM 21.1.3**. It differs from upstream stable by a point release and an LLVM major, so the S3 twin is compiled by a different rustc than every other target's. espup also installed its own GCC esp-15.2.0_20250920 and libclang esp-20.1.1_20250829, neither used; linking is done by ESP-IDF's own gcc 14.2.0_20241119 (xtensa and riscv).
- P4 ABI: ESP-IDF compiles with `-march=rv32imafc_zicsr_zifencei_xesppie -mabi=ilp32f`; Rust's target is `rv32imafc`, ABI `ilp32f` (object flags "RVC, single-float ABI"). Disassembly of the f32 probe on both targets matches gcc's argument registers (`fa0/fa1`; Xtensa windowed `entry`/`retw`, floats via `wfr`/`rfr`). The ABI is proved by link plus disassembly, not yet by running on a board.
- Emscripten: the repo's emsdk is 6.0.4 (clang 24.0.0git), the preflight container `emscripten/emsdk:6.0.7` is clang 24.0.0git. **rustc's LLVM (22) does not match emcc's (24).** It links and runs on both, because a `no_std` staticlib carries wasm object code, not bitcode; `-C linker-plugin-lto` or embedded bitcode would couple the versions. Rust 1.97's wasm objects declare bulk-memory, call-indirect-overlong, exception-handling, multivalue, nontrapping-fptoint, reference-types and sign-ext; the final module has no exception instructions and runs on Node 22.16. `firmware/web_runner/build.sh` runs `emsdk install latest`: the web runner is not pinned (only moy-spec's container is), and CI keys its toolchain cache on the hash of `build.sh`.

## Sizes and times

Install (this machine, user-level, `~/.rustup`):

| item | time | disk | download |
|---|---|---|---|
| `espup install --targets esp32s3` | 1m06 | 1.9 GB (rust 0.73 GB, gcc 0.79 GB, libclang 0.34 GB) | 388 MB (rust 180 MB, rust-src 6 MB, gcc 122 MB, libclang 80 MB) |
| nightly + miri + rust-src | 12 s | 0.70 GB | |
| `riscv32imafc` / `wasm32-unknown-emscripten` / `i686` std | ~8 s each; i686 failed once with a network stream error and took 4m21 on retry | 58 / 98 / 131 MB | |

Crate build (clean `target/`, one trivial crate): about 0.1 s for every target with a prebuilt core; **15.8 s for Xtensa** (builds `core` and `compiler_builtins` from source; the first `cargo +esp` run also fetches the standard library's lockfile dependencies from crates.io).

Library size, with `compiler_builtins` as rustc bundles it, then dropped:

| target | `.a` bundled | `.a` dropped |
|---|---|---|
| xtensa-esp32s3 | 785,660 | 3,380 |
| riscv32imafc | 5,626,158 | 404,488 |
| wasm32-emscripten | 3,099,974 | 2,740 |
| x86_64 | 4,443,112 | 165,072 |
| i686 | 3,563,664 | 104,922 |
| host cdylib `.so` | 6,368 | |

Image delta (the build's `App image:` line, probe linked vs not, dropped variant):

| board | base | with probe | delta |
|---|---|---|---|
| T-Deck | 3,822,992 | 3,823,872 | **+880** |
| Guition S3 | 3,790,272 | 3,791,168 | +896 |
| Zero | 2,520,544 | 2,521,408 | +864 |
| Waveshare P4 | 4,024,448 | 4,025,328 | **+880** |
| Guition P4 | 4,052,048 | 4,052,912 | +864 |

Those include the C usermod. ELF `text` delta: +680 (T-Deck), +868 (P4). With `compiler_builtins` bundled and left in: T-Deck **+11,216**, P4 **+20,016**.

Unix MicroPython (own `BUILD` dirs, same make lines as `make unix-micropython`): 64-bit text -516 / data +352 / file +4,088; 32-bit REPR_C text +1,568 / data +128 / file +68. Both import the module and return the right values; a panic aborts (exit 134).

Browser: `micropython.wasm` 1,410,018 base (742,387 gzipped); bundled `compiler_builtins` 1,412,728 (+2,710 / +1,309 gz); dropped **1,410,930 (+912 / +524 gz)**. A panic is `RuntimeError: Aborted()`.

Board builds ran with a warm ccache (T-Deck 54 s full build, 34-42 s with the probe; P4 53 s, 26-36 s): not a cold-CI figure.

## Findings, in order of how much they matter

1. **A `staticlib` silently replaces the target's libm.** It bundles `compiler_builtins`, which defines the C library's names (`sinf`, `sqrtf`, `fmod`, `memcpy`, `strlen`, and on bare metal the whole libm) as *weak* symbols. A weak definition counts for archive extraction, so when the archive precedes libm in the link (usermod libraries do, on every build) the linker takes Rust's port and never opens the board's. I diffed the linked ELFs: **40 newlib functions on the T-Deck and 38 on the P4 changed provider** (`sinf`, `cosf`, `powf`, `sqrtf`, `fmodf`, ...), `strlen`/`memcmp` on the browser, `sqrtf` on the unix build. Nothing warns: with the probe linked, MicroPython's `math` module would have run on Rust's libm port. Dropping the `compiler_builtins` members fixes it on all four, and turns a missing intrinsic into a link error instead (a 128-bit divide on a 32-bit target). Localizing the weak symbols with `objcopy` also works on ELF but `llvm-objcopy` cannot edit wasm symbols, so `ar d` is the uniform fix. It needs a CI guard (a symbol diff of the linked image) so a future kernel cannot reintroduce it.
2. **The hosted targets link only with a stub.** Their prebuilt `compiler_builtins` is built for unwinding and references `rust_eh_personality`; `undefined reference` on the unix link. An empty exported symbol in the crate fixes it (`panic = "abort"` means nothing calls it). Bare-metal targets do not need it.
3. **Xtensa needs `-Zbuild-std`, so it is a nightly-flavoured fork build.** There is no prebuilt core. It worked unmodified with `cargo +esp rustc --crate-type staticlib -Zbuild-std=core`. Pin it: espup takes the newest fork release unless given `--toolchain-version` (and `--crosstool-toolchain-version 14.2.0_20241119` would install the same gcc ESP-IDF pins).
4. **Language semantics diverge from the C twin on float code.** GCC contracts `a * b + c` to `madd.s`/`fmadd.s` by default; rustc never does. A bit-exact float path needs the C twin built with `-ffp-contract=off`. Integer paths (the raster) are unaffected.
5. **Unaligned loads** on the S3: Rust's `read_unaligned` lowers to four `l8ui` plus shifts and ors; gcc 14.2 lowers the `memcpy` idiom to four byte loads and four byte stores through the stack frame, then an `l32i` (at `-Os` and `-O2`). Rust's form is the shorter one; the timing is for the glass bench (sprint 1a item 5).
6. **Atomics work on both chips**: `s32c1i` on the S3, `amoadd.w.aqrl` on the P4 (`target_has_atomic = "32"`), no libcall.
7. **Miri and AddressSanitizer work on the host.** `cargo +nightly miri test --lib` passes (16 s including its sysroot build, 12 s nightly install) and rejects the deliberate out-of-bounds read as Undefined Behavior; `cargo test` passes it silently. A Rust staticlib built with `-Zsanitizer=address` linked into a C harness under GCC 11's `-fsanitize=address` reports `heap-buffer-overflow` with the Rust frame named. UBSan has no Rust equivalent (`-Zsanitizer=undefined` does not exist; Miri covers the Rust side). `cargo test` needs `--lib` (the crate's staticlib build otherwise insists on unwinding).
8. **MicroPython usermod integration is trivial**: the cmake twin is `target_link_libraries(usermod_x INTERFACE /path/lib.a)`, the make twin `LDFLAGS_USERMOD += lib.a`. No prior-art problem showed up for either; the ESP-IDF link accepted the archive with no CMake component machinery.

## CI

- The workflows never invoke Rust today. `ubuntu-latest` images ship rustup and a stable toolchain (GitHub's runner-images documentation; not checked on a runner). `jlumbroso/free-disk-space` wipes `/opt/hostedtoolcache` but rustup lives in `~/.rustup`, so it survives.
- Estimated cold cost per job: stable targets 8-30 s of `rustup target add`; espup 66 s here (388 MB, or 186 MB fetching only rust + rust-src from `esp-rs/rust-build`); nightly + miri 12 s; the crate builds 16 s. The host lane (`host.sh`: ctypes, tests, Miri, ASan) is 3 s warm, about 30 s with Miri's first sysroot build and the nightly install. `tools/preflight.sh` on this worktree took 7m56 and is green. The three S3 board jobs would pay espup and the crate build (about 1.5 to 2 minutes cold), the two P4 jobs only a `rustup target add` and the crate build, on top of the existing ESP-IDF builds.
- Caching: the Xtensa toolchain is 1.9 GB and repository Actions cache is 10 GB with five boards' ccache already capped to fit (`CCACHE_MAXSIZE: 400M`, `firmware-build.yml`). Not worth caching: 66 s of install beats a 1.9 GB entry; cache `~/.cargo/registry` (the build-std lockfile dependencies) only.
- Pin everything the probe floated: `espup install --toolchain-version 1.97.0.0 --crosstool-toolchain-version 14.2.0_20241119`, a `rust-toolchain.toml` for stable, a dated nightly for Miri/ASan, and the emsdk version.

## What is left

- Run the probe on glass (S3 and P4) and in the real unaligned-load and icache benches (sprint 1a item 5); this phase proved links and ABI by disassembly only.
- The C twin and the real component (parallel work); compare the image delta of the real component against the +880 B floor measured here (the floor is the toolchain's cost, not the component's).
- CI: a guard that diffs the linked image's libm/libc symbol providers against the C build, since a regression of finding 1 is silent.
- Decide pinning for the emsdk in `firmware/web_runner/build.sh`; Rust is indifferent to 6.0.4 vs 6.0.7 but the owner's reproducibility rule applies.

### nikola-j — 2026-10-05

## Sprint 1a: the C twin's numbers (2026-10-06)

Branch `kernel-1a` (local, not pushed) over dev 32ece56: `ddfa3511` (moycore `perf_read`) and `48c3e83e` (the C twin, the hook, the harness, the tests). The Python index stays what every image freezes; a build takes a twin only when `MOY_INDEX_IMPL=c|rust`. Harness: `tools/moy_index_spike.py` (`host`, `sanitize`, `sizes`, `--board S3 bench`, `ci-time`); the Rust twin plugs in by supplying `native/moy_index/rust/build.sh TARGET` (targets in the harness header). Raw JSON: `.build/moy_index_spike/` in that worktree.

**What the C twin is.** `native/moy_index/moy_index.h` (the ABI both twins implement; allocation imported from the host), `moy_index.c` (969 B of S3 code, 10 functions), and `modmoy_index.c` (the MicroPython binding both twins share, an extensible `moy_index`). Rows live in the MicroPython gc heap through the host import: 0 B `.data`/`.bss` on every target.

### 1–2. Links into all five firmware targets and the web runner; 4. image deltas

App image (`*_app.bin`) built py and built c from the same tree. Every board image bakes the browser bundle, so its delta includes the bundle's.

| target | py bytes | c bytes | delta | of it the bundle | twin code + binding (map) |
|---|---|---|---|---|---|
| web `micropython.wasm` | 1,410,044 | 1,411,679 | +1,635 | | |
| web `micropython.wasm.gz` | 742,443 | 742,969 | +526 | | |
| web bundle (all `.gz`) | 811,337 | 811,863 | +526 | | |
| tdeck | 3,823,152 | 3,824,816 | +1,664 | +526 | 993 + 906 |
| guition_s3 | 3,790,496 | 3,792,144 | +1,648 | +526 | 993 + 906 |
| p4 | 4,024,656 | 4,026,736 | +2,080 | +526 | 1,310 + 990 |
| guition_p4 | 4,052,240 | 4,054,336 | +2,096 | +526 | 1,310 + 990 |
| xiao_zero | 2,520,608 | 2,523,280 | +2,672 | +526 | 1,005 + 910 |

The consoles' delta is net of the frozen `moy_index.py` they stop carrying; the Zero never froze it. The web build is emsdk 6.0.4, which is what `firmware/web_runner/build.sh` installed here (it takes `latest`; moybyte's web runner has no pin of its own). The browser twin was run under node: `import moy_index` is the builtin, and it interns, finds, refuses a stale handle.

### 3. Host (ctypes) and the desktop MicroPython

- `tests/test_moy_index.py`: all 16 cases over the C twin through ctypes (`BINDINGS["c"]`), beside the Python twin.
- `tests/test_moy_index_twins.py`: that same file run on the desktop MicroPython, both object models (64-bit, and 32-bit REPR_C), over the native module (16/16 each); a 30,000-call seeded random walk against the Python twin (fills the table, forged and released handles, NUL and UTF-8 paths), every answer and exception identical.
- The store trace (`tests/test_semantic_traces.py`) is pinned over the native index on both object models: STORE_TRACE line for line.
- Mutation check: moving the free-slot hint by one slipped past the interface suite and was caught by the random walk and the fuzz.

### Containment: ASan + UBSan, fuzz

- The suite over ctypes with the library built `-fsanitize=address,undefined` (CPython under `LD_PRELOAD` libasan): 33 passed.
- `native/moy_index/fuzz_index.c`: an API-sequence program against a model, every answer checked, every byte returned and every free held to its allocation size, allocations refused on an input-set countdown so the out-of-memory paths run and must leave the table unchanged. Seeded driver: 2,000 programs, clean, 24 s. libFuzzer (clang 14): 42,136 runs in 181 s, cov 197, features 1,301, corpus 354, no finding.
- In CI (through the suite): the seeded fuzz under ASan+UBSan, 300 programs.

### 5. The bench on the S3s, under the counters

`moycore.perf_read()` (new) brackets each window; counter 0 is cycles, counter 1 one event per run; min of 5; 64 paths of 36 bytes × 50 rounds, per call. "abi" rows drive the ABI from C (`moy_index_bench`, a build-only module); "vm" rows are a Python caller's `idx.intern(p)` / `idx.path(h)`.

| Guition S3, per call | cycles | insn | IPC | loads | dstall | istall |
|---|---|---|---|---|---|---|
| py: vm `intern` (live row) | 3,242 | 2,108 | 0.65 | 533 | 2.0 | 81.9 |
| py: vm `path` | 6,594 | 4,243 | 0.64 | 1,067 | 2.9 | 168.5 |
| c: vm `intern` | 876 | 626 | 0.72 | 167 | 1.0 | 19.1 |
| c: vm `path` | 1,954 | 1,201 | 0.62 | 260 | 176 | 31.5 |
| c: abi `intern` (live row) | 428 | 343 | 0.80 | 87 | 0 | 5.0 |
| c: abi `path` | 54 | 39 | 0.72 | 11 | 0 | 0 |
| c: abi `valid` | 47 | 33 | 0.70 | 9 | 0 | 0 |
| c: abi release + intern | 1,966 | 1,319 | 0.67 | 227 | 0.2 | 13.8 |

The T-Deck agrees within 4% on every row (py intern 3,253 / path 6,606; c intern 889 / path 2,020). C `path` allocates its str (`mp_obj_new_str_copy`); with `mp_obj_new_str`, which validates and searches the qstr pools, it was 7,478 cycles, slower than Python's.

- **Unaligned loads.** The S3 core has no counter for them, so the twin's own code was read: 386 instructions, 72 `l32i`, 8 `l16ui` (the uint16 hash table), 2–3 `l8ui` (the FNV hash's byte loop, inherent to hashing bytes), 15 `l32r`; no word access split into bytes. This is the census the Rust twin's code is held to.
- **Instruction cache.** `I_STALL_CACHE_MISS` reads 0.0 on every row, as `runtime/dev_channel.py` says it must (the S3 core has no cache of its own); `I_STALL_ALL` sees Espressif's cache and is the reading used.

### 5. No regression against sprint 0's store readings — one finding

A/B on the same boards, same session, py image then twin image (`tools/mem_census.py` scan and launcher, plus the index's real caller: `moy_catalogue.catalogue` with the index beside `moy_carts.catalogue` without it, medians of 5).

| | Guition S3 py | Guition S3 c | T-Deck py | T-Deck c |
|---|---|---|---|---|
| shelf (carts) | 46 | 46 | 87 | 87 |
| catalogue with the index, µs | 2,161,935 | 2,209,170 | 6,291,646 | 6,288,313 |
| store alone (no index), µs | 2,147,868 | 2,199,080 | 6,262,186 | 6,266,539 |
| the index's share, ms | 14.1 | 10.1 | 29.5 | 21.8 |
| census scan, ms | 2,150–2,159 | 2,185–2,208 | 6,264 | 6,272 |
| launcher items / ctor, µs | 563 / 541 | 560 / 563 | 895 / 529 | 902 / 548 |
| store alone: cycles | 515.5 M | 526.8 M | 1,501.6 M | 1,504.5 M |
| store alone: istall cycles | 43.2 M | 54.7 M | 41.3 M | 45.6 M |
| store alone: insn | 180.6 M | 180.7 M | 567.0 M | 566.7 M |

**On the Guition S3 the twin image is +2.4% on the store's read, a path that never calls the index**, and the added instruction-fetch stalls (+11.5 M cycles) are all of it (the instructions are the same). A diagnostic image with the C module compiled in but the Python index still frozen and used measured the same: store alone 2,195,286 µs, istall 54.7 M. So it is the image's layout, not the twin's behaviour: adding ~1.9 KB moved the code after it in flash, and the store's hot path takes more cache stalls. On the T-Deck the same change is +0.07% (+4.2 M istall cycles). The py image was stable across a reboot and a reflash (medians 2,146,635 / 2,148,590 / 2,147,868 µs). §4.1's placement risk is real and per board, and any image change can move it, a Rust twin's included.

Internal SRAM: the twin adds no `.data`/`.bss`. On a fresh boot of the twin image the Guition S3's idle desk read 92,991 B free / 51,200 B largest. The suite's guard (the module-free image's 94,867 / 55,296, within its allowance) passes. The WiFi + BLE `mem_census sram` reading was not taken.

### Suites

- Guition S3, twin image: 43 passed, 2 skipped, 1 failed. The failure was the wasm idle-SRAM guard, on a desk my bench and census had used (81,807 free); it passes on a fresh boot.
- Default images built from the branch: Guition S3 44 passed, 2 skipped; T-Deck 42 passed, 1 skipped. Both boards are back on them, and the T-Deck is at volume 0.
- The P4s and the Zero were built only.

### 6. CI time

The twin's tests (interface suite over ctypes, VM runs on both object models, random walk, seeded sanitizer fuzz, the native store trace): 8.4 s cold, 8.6 s warm, serial, on this machine. The fuzz is 4.9 s and the random walk 1.9 s of that. `make unix-micropython` compiles two more small files. preflight is green; its serial suite outlasts a 10-minute shell here, so it ran with `PYTEST_ADDOPTS="-p xdist -n 8"`. The `--web` half was run by hand: the browser builds, the blob check, and 26/26 Chrome tests.

### Not measured

- WiFi + BLE internal SRAM.
- A bench on a P4 (the spike asks for an S3).
- The pinned-emscripten question: the web runner here builds under whatever emsdk it installed (6.0.4).
- The Rust twin: next phase, through the same harness.

### nikola-j — 2026-10-06

## Sprint 1a: the Rust twin, side by side with the C twin (2026-10-06)

Branch `kernel-1a-rs` (local, not pushed) over dev 8207d2b: `b8257824` (the Rust twin, its toolchain pins, the harness hooks) and `2984d291` (the link-map guard). Both twins were measured from this one tree in one session: the C twin's sizes, browser figure, bench, census and libFuzzer run were taken again here, so its numbers below differ slightly from the C comment's, which came from an older tree and emscripten 6.0.4. Same harness throughout (`tools/moy_index_spike.py`, `--impl c|rust`). Raw JSON is in `.build/moy_index_spike/` of that worktree. The Python index stays what every image freezes.

**What the Rust twin is.** `native/moy_index/rust/` is a `no_std` crate exporting `moy_index.h` call for call, with the same algorithm as the C twin: slots that grow by doubling, FNV-1a, and an open-addressed `u16` table of slot + 1 with tombstones. It returns the same handles in the same order. The table is safe Rust over `alloc::Vec` with fallible `try_reserve_exact`. Its bytes come from the host's two imports through a `GlobalAlloc`, and `panic = "abort"` makes a panic call the C library's `abort()`. Lines 1–257 of `src/lib.rs` (the table) contain no `unsafe`. The `unsafe` is in lines 258–438: the allocator, the runtime hooks and the 10 C-ABI functions, 17 sites in all. That is 320 non-comment lines of Rust against 238 of C. The binding, the interface suite, the fuzz driver and the tables are shared and unchanged; one shared test, the in-suite seeded fuzz, now also runs once per native twin under test.

### The decision table

| measure | C twin | Rust twin |
|---|---|---|
| links into all 5 firmware targets + browser | yes | yes, with the drop (below) |
| board image delta vs py, S3 consoles / Zero / P4s | +1,680–1,712 / +2,704 / +2,128 | +3,520–3,664 / +4,688 / +4,000–4,016 |
| of that, the browser bundle every image bakes (.gz) | +561 | +1,789 |
| twin's own code on S3 / P4 / wasm (map) | 993 / 1,310 / 1,595 B | 1,679 / 1,890 / 3,518 B |
| `.data` + `.bss` | 0 | 0 |
| S3 `intern` (live row), from C | 428 cycles | 622 cycles (×1.45) |
| S3 `path` / `valid`, from C | 54.5 / 47.4 | 56.5 / 49.9 |
| S3 release + intern, from C | 1,968 | 2,287 (×1.16) |
| S3 `idx.intern(p)` / `idx.path(h)` from Python | 879 / 1,966 | 1,037 / 1,996 |
| Guition S3 store read, twin image vs py | +2.25% | +1.65% |
| T-Deck store read, twin image vs py | +1.35% | +1.23% |
| split word loads in the twin's S3 code | none | none |
| host: ctypes + desktop MicroPython, both object models | pass | pass |
| ASan+UBSan suite, seeded fuzz 2,000 programs, libFuzzer 180 s | clean | clean |
| Miri on the crate's own tests | — | clean |
| cargo-fuzz 180 s | — | clean |
| CI time of the twin's tests | 7.2 s | +5.7 s (12.9 s with both twins), plus Miri 61 s warm |
| compilers | ESP-IDF gcc 14.2, emcc 6.0.7, host gcc/clang | the same, plus upstream rustc 1.97.1, Espressif's fork 1.97.0.0, and nightly-2026-10-05 |

### 1–2, 4. Sizes, every target (bytes)

`*_app.bin`, built py, C and Rust from the same tree. Each twin's image bakes its own browser build, so a board's delta includes that twin's bundle delta. The browser numbers are all emscripten 6.0.7, the pin dev 1302d32 added; the C twin's browser figure was rebuilt under it.

| target | py | C | C Δ | Rust | Rust Δ | Rust − C |
|---|---|---|---|---|---|---|
| web `micropython.wasm` | 1,409,801 | 1,411,437 | +1,636 | 1,413,191 | +3,390 | +1,754 |
| web `micropython.wasm.gz` | 742,311 | 742,872 | +561 | 744,100 | +1,789 | +1,228 |
| web bundle (all `.gz`) | 811,190 | 811,751 | +561 | 812,979 | +1,789 | +1,228 |
| tdeck | 3,822,992 | 3,824,704 | +1,712 | 3,826,656 | +3,664 | +1,952 |
| guition_s3 | 3,790,336 | 3,792,016 | +1,680 | 3,793,856 | +3,520 | +1,840 |
| xiao_zero | 2,520,464 | 2,523,168 | +2,704 | 2,525,152 | +4,688 | +1,984 |
| p4 | 4,024,512 | 4,026,640 | +2,128 | 4,028,528 | +4,016 | +1,888 |
| guition_p4 | 4,052,096 | 4,054,224 | +2,128 | 4,056,096 | +4,000 | +1,872 |

What each board's image carries apart from the bundle (its Δ minus the bundle's): T-Deck C 1,151 / Rust 1,875; Guition S3 1,119 / 1,731; Zero 2,143 / 2,899 (the Zero never froze `moy_index.py`); P4s 1,567 / 2,211–2,227.

Twin code + binding from the link map: S3 consoles C 993 + 906, Rust 1,679 + 934; Zero 1,005 + 910 against 1,683 + 942; P4s 1,310 + 998 against 1,890 + 1,012; wasm 1,595 + 1,199 against 3,518 + 1,199. The binding is the same source in both; its 14–32 B difference is how the map charges it. Where the Rust bytes go:
- On the S3 object, about 250 B are `alloc`'s Vec growth paths (`grow_one`, `finish_grow`, `handle_error`, `capacity_overflow`). They stay even though every growth goes through `try_reserve_exact` first, because `push`, `resize` and `extend_from_slice` keep their own grow path and stable Rust has no fallible push.
- About 40 B are panic stubs (`panic_bounds_check`, `panic_nounwind_fmt`).
- In wasm the growth paths are 766 B, the panic stubs 37 B, and 96 B are panic-location rodata.
- What is left is the table plus inlined bounds checks: 1,614 B on the S3 against C's 993.

Static library after the drop: Xtensa 8,834 B, riscv32 12,074, wasm 10,174, x86_64 16,894, i686 13,354. As rustc bundles it: 684,424 / 5,632,906 / 3,107,406 / 4,453,942 / 3,572,216.

### 5. Speed on the S3s, under the counters

Each figure is per call, the minimum of 5 windows, over 64 paths of 36 bytes × 50 rounds. The `abi` rows drive the ABI from C (`moy_index_bench`, in the bench image only); the `vm` rows are a Python caller, read from the plain image the size table measures. The two images differ in layout only.

| per call | Guition S3 C | Guition S3 Rust | T-Deck C | T-Deck Rust |
|---|---|---|---|---|
| abi intern (live row): cycles | 428.0 | 621.7 | 428.1 | 621.5 |
| ↳ insn / IPC / loads / istall | 342.8 / 0.80 / 87.2 / 5.0 | 386.2 / 0.62 / 90.3 / 6.5 | 342.8 / 0.80 / 87.4 / 5.0 | 386.1 / 0.62 / 90.4 / 6.3 |
| abi path | 54.5 | 56.5 | 54.3 | 56.5 |
| abi valid | 47.4 | 49.9 | 47.2 | 49.3 |
| abi release + intern | 1,968.4 | 2,286.8 | 1,996.4 | 2,319.0 |
| vm `idx.intern(p)` | 878.5 | 1,036.9 | 890.9 | 1,049.3 |
| vm `idx.path(h)` | 1,966.2 | 1,995.6 | 2,043.3 | 2,031.7 |
| py image: vm intern / path | 3,237.1 / 6,591.2 | | 3,258.5 / 6,617.3 | |

- **Why `intern` is slower in Rust.** `intern` hashes its 36-byte path every call (FNV-1a), and the calls that do not hash (`path`, `valid`) are within 2–3 cycles of C. GCC compiles the byte loop as an Xtensa zero-overhead `loop`. The fork's LLVM 21 emits `l8ui / xor / mull / addi / bne`, a taken branch per byte. `-C llvm-args=--force-hardware-loops` crashes the fork's rustc (exit 101, building `compiler_builtins`), so there is no switch for it. Both twins call the same ROM `memcmp`.
- **Unaligned loads.** The S3 core has no counter for them, so the twin's own code was read.
  - C: 386 instructions, 72 `l32i`, 8 `l16ui`, 3 `l8ui`, 15 `l32r`.
  - Rust: 663 instructions, 111 `l32i`, 7 `l16ui`, 2 `l8ui`, 49 `l32r`, counting its growth and panic stubs.
  - Neither splits a word access into bytes; the `l8ui` are the hash loop.
- **Instruction cache.** `I_STALL_CACHE_MISS` reads 0.0 on every row in both twins (the S3 core has no cache of its own). `I_STALL_ALL` is the `istall` column.

### 5. The store read: no-regression against sprint 0, py / C / Rust in one session

These are the plain images, each baking the py browser console, flashed one after another on the same board. The figures are the median of 5 alternating runs of `moy_catalogue.catalogue`, with the index and without it, then one run of each under the counters, and `tools/mem_census.py` scan and launcher.

| | Guition S3 py | Guition S3 C | Guition S3 Rust | T-Deck py | T-Deck C | T-Deck Rust |
|---|---|---|---|---|---|---|
| shelf (carts) | 46 | 46 | 46 | 87 | 87 | 87 |
| store alone, µs | 2,147,301 | 2,195,531 | 2,182,736 | 6,248,799 | 6,333,384 | 6,325,510 |
| ↳ vs py | | +2.25% | +1.65% | | +1.35% | +1.23% |
| with the index, µs | 2,162,114 | 2,209,163 | 2,192,203 | 6,277,326 | 6,351,979 | 6,347,229 |
| the index's share, ms | 14.8 | 11.6 | 9.5 | 28.3 | 19.0 | 21.6 |
| store alone: cycles | 515.3 M | 526.6 M | 523.8 M | 1,498.0 M | 1,518.0 M | 1,517.4 M |
| store alone: istall | 43.1 M | 54.7 M | 51.8 M | 41.4 M | 45.8 M | 43.3 M |
| store alone: insn | 180.5 M | 180.6 M | 180.6 M | 565.8 M | 573.0 M | 573.9 M |
| census scan, ms | 2,164 | 2,208 | 2,196 | 6,248 | 6,342 | 6,331 |
| launcher items / ctor, µs | 565 / 538 | 548 / 558 | 574 / 549 | 889 / 541 | 904 / 556 | 899 / 549 |

- **Guition S3.** The C twin reproduces its +2.4% placement finding (+2.25% here, +11.6 M istall cycles, the same instructions). The Rust image moves the same path by +1.65% (+8.7 M istall cycles, the same instructions). The bench images (each with `moy_index_bench`) read C 2,186,275 µs and Rust 2,200,395.
- **T-Deck.** In this session both twin images retire +1.3% more instructions on the store read than the py image, where the C twin's session read them equal, so this delta is not placement alone. C and Rust are within 0.1% of each other. The first of each five T-Deck catalogue pairs was an outlier (−0.3 to −0.8 s or +0.7 to +1.3 s), and the medians absorb it.

### 3. Host and containment

| check | C | Rust |
|---|---|---|
| `tests/test_moy_index.py` over ctypes (16 cases) | pass | pass |
| the same on the desktop MicroPython: 64-bit, and 32-bit REPR_C under one GIL (`build-moybyte-board`) | 16/16 each | 16/16 each |
| 30,000-call random walk against the Python twin | identical | identical |
| the store trace over the native index | line for line | line for line |
| `host` run in total | | 56 passed |
| suite over ctypes, library built ASan+UBSan (ASan for Rust) | pass | 50 passed (Python, C and Rust bindings) |
| seeded fuzz, 2,000 programs, gcc 11 ASan+UBSan | clean, 20.2 s | clean, 19.0–19.3 s |
| libFuzzer, 180 s, fresh corpus, back to back, clang 14 | 39,321 runs, cov 196, ft 1,291, corpus 345 | 43,500 runs, cov 260, ft 1,755, corpus 375 |
| `cargo test` (9 tests: interface, refused allocation at every point, random walk vs a model, the ABI through raw pointers, the allocator) | — | 9 passed, 0.2 s |
| Miri on those tests | — | 8 passed, 1 ignored (the 262,143-reuse wrap: minutes under Miri); 61 s warm, 152 s cold |
| cargo-fuzz, 180 s, fresh corpus (the safe API against a model, refused allocations, Rust's own ASan + libFuzzer) | — | 24,606 runs, cov 556, ft 2,622, corpus 451, no finding |
| UndefinedBehaviorSanitizer | gcc's and clang's | none exists for Rust. The sanitizer and fuzz libraries build with overflow checks and debug assertions, and Miri checks the crate's tests for UB |

- **Coverage numbers do not compare across columns.** Both libFuzzer runs count the shared C driver plus the twin. The Rust twin's coverage instrumentation (`host-fuzz`, what cargo-fuzz passes) also counts its inlined `core`/`alloc` code.
- **libFuzzer runs without ASLR, for both twins.** On this machine clang 14's ASan runtime segfaults in its own init (`SizeClassAllocator64::Init` → `internal_mmap`) on 25–45% of starts, with either twin's binary, under Linux 6.8's mmap entropy. The harness now runs libFuzzer under `setarch -R`.

### The guard, and the drop the probe missed

`tools/link_providers.py` reads a GNU ld or wasm-ld map and names each global symbol's provider. It fails when a Rust object (an `*.rcgu.o` member, or any member of an archive that holds one) defines anything outside Rust's own names and the crate's `moy_` exports. It runs after every image's link: the boards (`tools/esp32_build_lib.sh`), the browser (`build.sh` now writes the wasm-ld map) and both desktop MicroPython builds. That costs ~0.5 s per board map and ~0.15 s per browser or unix map. `tests/test_link_providers.py` holds it on both map formats.

Proof, linked against the twin with `compiler_builtins` kept (`MOY_INDEX_RUST_KEEP_BUILTINS=1`):
- **T-Deck:** the build fails at the guard, naming 43 C names. Diffed against the C-twin image, 41 of them moved off newlib/libgcc: acosf … truncf, sqrt, floor, ceil, fmod, `__fixunsdfdi`. Two (`__udivti3`, `__umodti3`) are new.
- **Browser:** fails, 32 names. They are `memcpy`, `memset`, `memcmp`, `strlen`, `sqrt`/`sqrtf`, `fabs`/`fabsf`, `floor`, `fmod`/`fmodf`, and 21 soft-float/128-bit builtins, all moved off emscripten's libc and `libclang_rt.builtins`.
- **Desktop MicroPython:** fails, 11 names, including `__popcountdi2` from a compiler-rt object.
- **Waveshare P4:** the link fails before the guard, with "can't link soft-float modules with single-float modules". rustc bundles compiler-rt's `bswapsi2.o` and `popcountsi2.o` built for ilp32, against the image's ilp32f.

**The probe's `drop_builtins.sh` was incomplete.** It deletes the `compiler_builtins-*` members only. On riscv32 and x86, rustc also bundles 25–36 compiler-rt C objects under hashed names (`45c91108d938afe8-popcountsi2.o`, …), which carry strong definitions and are soft-float on riscv32. The probe's own "dropped" unix image took `__popcountdi2` from one; the guard flags it on the probe's map. The twin's `build.sh` keeps only the crate's own object (one member, under `lto`), and the probe README now says so.

### 6. CI time

- The twins' tests (interface suite over ctypes, VM runs on both object models, random walk, seeded sanitizer fuzz, the native store trace) take 7.2 s with only the C twin and 12.9 s with both, cold and warm, run serially on this machine. Rust adds fuzz 3.6 s and walk 1.5 s.
- `make unix-micropython` warm takes 7.8 s for C and 8.1–8.2 s for Rust.
- Outside that suite: Miri 61 s warm (152 s with its sysroot build) and `cargo test` 0.2 s. Neither Miri nor cargo-fuzz is wired into preflight or CI; they run from the harness (`sanitize --impl rust`).
- preflight is green on this branch with `PYTEST_ADDOPTS="-p xdist -n 8"`, because its serial suite outlasts a 10-minute shell. Its first run failed while collecting `tests/test_doom_cart.py`: xdist workers raced the host wasm binding's build (OSError). The rerun was green.

### The costs that are not measurements

- **Two Rust compilers and a nightly, on top of today's toolchains.**
  - Upstream rustc 1.97.1 (LLVM 22.1) builds the P4s, the browser and the host.
  - Espressif's fork 1.97.0.0 (LLVM 21.1, a 1.97.0 nightly) builds the S3s, which needs `-Zbuild-std=core,alloc`.
  - nightly-2026-10-05 (LLVM 23.1) runs Miri, `-Zsanitizer=address` and cargo-fuzz.
  - A browser build then involves three LLVMs: 21 is unused there, 22 compiles the Rust object, and 24 is emcc's linker. It links because the staticlib holds wasm object code, not bitcode.
- **Pins.**
  - Upstream is pinned in `native/moy_index/rust/rust-toolchain.toml`; the fork (espup 0.17.1) and the nightly in its `build.sh`.
  - `tools/rust_tree.sh` puts each toolchain at its pin before a build uses it, the way `mpy_tree.sh`/`emsdk_tree.sh` do. It installs user-level only (`~/.rustup`, `~/.cargo`, `~/.cache/moybyte`), refuses a floating channel, and reads the result back.
  - A build at the pin pays a 0.2 s check. `tests/test_rust_tree.py` covers it with 6 cases on stub `rustup`/`rustc`/`espup`.
- **Disk.**
  - 1.97.1 (minimal profile + 3 targets): 878 MB.
  - The fork: 1.9 GB, of which espup's GCC and libclang, unused, are ~1.1 GB.
  - nightly + miri + rust-src: 701 MB.
  - `~/.cargo/registry`: 414 MB (build-std's lockfile dependencies, cargo-fuzz's crates).
  - The twin's target directories: 425 MB per worktree.
- **Install times (here).** 1.97.1 with its targets: 26 s. The nightly: 21.5 s. The fork: 66 s in the probe; it was already at the pin here and not reinstalled. cargo-fuzz: 14.5 s (`cargo install`).
- **Build times.** The S3 library takes 14.7 s cold (`build-std` compiles core and alloc); every other target takes ~0.3 s; warm builds 0.1–0.4 s.
- **The workarounds a Rust build carries.**
  1. The drop, now extended to compiler-rt's objects. Without it the image silently swaps libm (or, on the P4, fails to link).
  2. An empty `rust_eh_personality` on the hosted targets.
  3. `-Zbuild-std` on Xtensa.
  4. The ctypes shared library linked `--whole-archive`, because the shim pulls no member.
  5. The crate's allocator, panic handler and personality stub gated off under `cfg(test)`/`cfg(fuzzing)`, so it can link into a std binary.
  6. Its `abort()` panic, which needs a C library on every target.
- **The guard** runs in every image build, CI's included.
- **Float semantics.** The index has no float code, so the probe's FMA-contraction finding did not apply here.

### Boards

- Both S3s are back on default (`py`) images built from this branch, image `da3a2fdf`, whose tree differs from `2984d291` only in `native/moy_index/rust/build.sh`'s fuzz-corpus path, which no image compiles.
- `tools/board.py pass`: T-Deck 42 passed, 1 skipped; Guition S3 44 passed, 2 skipped.
- The T-Deck is at volume 0.
- The P4s and the Zero were built only, for both twins.

### Not measured

- WiFi + BLE internal SRAM, for either twin.
- A bench on a P4, and either twin running on glass on the P4s or the Zero.
- A size- or speed-tuned Rust variant. What is measured is idiomatic safe Rust. Avoiding Vec's growth paths or hand-hoisting the hash loop would both need `unsafe` or nightly features, and neither was tried.
- Reinstalling the fork under its pin (it was already at 1.97.0.0).
- CI wiring for Miri and cargo-fuzz.

### nikola-j — 2026-10-06

**Two owner decisions, 2026-10-06.** Recorded in `docs/native_kernel_2026-09.md` (§5, §6, §6.2); dev has the doc commit `36115eaf` and the deletion `5d9bd36f` (unpushed until the owner pushes).

**1. The kernel's language is C.** Evidence: the C twin (6005099497), the side-by-side (6007533482), the Rust probe (6003372477). The reasons:
- On the S3 (Xtensa) Rust needs Espressif's forked nightly compiler.
- That compiler cannot use the S3's zero-overhead loop: `intern` ran 428 → 622 cycles, and forcing the loop crashes the fork.
- Rust's bundled compiler_builtins and compiler-rt shadow the board's libc/libm silently; on the P4, linking them fails on the float ABI.
- Rust doubles code size on a small component.
- The kernel is mostly glue to C.

The P4 (RISC-V) side worked with upstream Rust. Containment stays mandatory either way (§5: ASan/UBSan, fuzzing, crash-only kernel, handles). Rust is revisited per subsystem when upstream LLVM's Xtensa support matures, or for a self-contained core behind a narrow C interface; the spike's six items are the bar. The Rust twin, `rust_tree.sh`, the toolchain pins and the link-map guard (`link_providers.py`) are deleted; `experiments/rust_probe/` stays as the record.

**2. The order: 0, 1a, then sprint 2 (the spine) BEFORE 1b (the native store), then 3, 4, and 5–7 or the narrowed scope (§10 question 8, before sprint 5).** Each sprint still opens with its carve.

**What each sprint absorbs** (open issues whose features land in its subsystems; designed in natively, nothing built in Python and ported; apps-only issues and trackers not listed):

| sprint | open issues |
|---|---|
| **2, spine** | #160 crash-loop guard; #143 friendly failure (the recovery screen's words) |
| **1b, store** | #162 namespaced ids; #131 multi-kid profiles; #136 version time machine; #127 backup/export; #122 online sharing with #125 publish, #123 gallery index, #195 browser leg; #235 store aging, sharded `/moy/carts` |
| **3, input** | #26 BLE keyboard/mouse/joypad; #83 P4 USB HID host; #196 T-Deck always-raw keyboard |
| **3, audio** | #82 P4 ES8311; #70 sound packs |
| **3, frame tail and glass** | #130 power management; #126 on-device capture; #226's idle screensaver |
| **4, cart path** | #133 network verb (+ #134 leaderboards on it); #212 debug mode; #228 3D (`docs/engine3d_2026-10.md`); #7 ESP-NOW sharing; #227 native carts; #231 file picker for compiled carts; #192 the C play path; #226's time verb; #143's error and fit panels |
| **6–7, toolkit and WMs** | #135 localization glyphs; theming (`docs/theming_2026-09.md`); Studio docking (`docs/studio_2026-09.md`); charm #140 (tracker), #141, #142, #144–#146, #148; #177 hover feedback; #132 clipboard; #129 OOBE |

Checked against the owner's grouping: added #235 (store layout), #231, #227 and #192 (cart path), #226's idle screensaver (frame tail) and time verb (cart path), and #123/#195 under sharing. #143 is placed in sprints 2 and 4 rather than 6–7: its dead-end screens (the recovery screen, the error and fit panels) are native from those sprints.

### nikola-j — 2026-10-06

## Boot shelf scan, profiled: where the S3s' 7 s and 2.2 s go (sprint 1b input)

Measurement only: no product code changed, no reflash. The probes (timing wrappers around `os.listdir`/`stat`/`open`/`read`, `json.loads` and `icon_rows`, a RAM-stubbed rerun, a `sys.modules` proxy over `moy_sd`, and replays of alternative access patterns) were pushed through the `py` verb into each console's scratch namespace and gone at the next reboot. Boards: T-Deck (87 carts, `/sd/moybyte/carts`, card on the panel's SPI host 1 at 20 MHz via `moy_sd`) and Guition S3 (46 carts, same path, plain `machine.SDCard` on SPI3 pins of its own), on the images they carried (`FIRMWARE_VERSION` 5). **3 fresh unarmed boots per board**, each probed on the live console before anything else ran; every figure below is the same to within 0.1% across the three. One further boot per board with the census trace armed, for the boot's own scan figure; the arm file was removed and both boards rebooted back to a clean launcher (T-Deck volume untouched).

### The answer

**C can remove 7% of the T-Deck's scan and 10% of the Guition S3's** if it keeps the access pattern: that is all of the Python that runs (`json.loads`, `icon_rows`, dicts, strings, handle index). Parsing and Python overhead by the words of the question alone are 3.7% / 5.4%. Adding what only C removes on the T-Deck (its block device is a Python class, 6.2%; the collector's 3 pauses the scan's garbage causes, 6.2%) the ceiling is **19% / 10%**.

**The card and the bus are 77% of the T-Deck's scan and C cannot remove them** (5,229 of 6,765 ms is time inside the native `moy_sd.read`); with FatFS and the VFS under it the I/O is 87%. On the Guition the I/O is 90% (1,962 of 2,184 ms; its card path is native, so card, bus and FatFS cannot be separated).

**But that I/O is mostly the same sectors read again, which is an access-pattern fact, not a language one.** The T-Deck's scan makes 7,578 `moy_sd.read` calls and touches **642 distinct blocks**: 6,936 reads (91.5%) are repeats of the directory and FAT sectors every path lookup walks again. Each cart costs 7 path lookups (the folder test, manifest, main script, config, flags, `scenes/` listing, sprites; 609 on the T-Deck) and every one walks `/sd` → `moybyte` → `carts` (11 sectors on the T-Deck) → the cart folder from the top. The bytes themselves are 169 KB (T-Deck) and 55 KB (Guition): 0.1-0.25 s of the T-Deck's 6.8 s.

### The scan, by mechanism (median of 3 fresh boots)

| T-Deck, 87 carts, 6,765 ms (77.8 ms/cart) | ms | % |
|---|---|---|
| card + bus: native `moy_sd.read`, 7,578 calls, 7,664 sectors | 5,229 | 77.3 |
| block-device glue in Python (`readblocks` + `import moy_sd` per call, 55 µs × 7,578) | 417 | 6.2 |
| collector: 3 collections (0 on a warm rerun, see below) | 421 | 6.2 |
| Python scan code, I/O stubbed to RAM | 479 | 7.1 |
| ↳ `json.loads` | 128 | 1.9 |
| ↳ `icon_rows` | 232 | 3.4 |
| ↳ dict building, strings, handle index, exceptions | 119 | 1.8 |
| residual: FatFS + VFS C code, allocation | 219 | 3.2 |

| Guition S3, 46 carts, 2,184 ms (47.5 ms/cart) | ms | % |
|---|---|---|
| I/O: card + bus + FatFS + VFS (not separable; no Python in the path) | 1,962 | 89.8 |
| Python scan code, I/O stubbed to RAM | 222 | 10.2 |
| ↳ `json.loads` / `icon_rows` / the rest | 57 / 105 / 60 | 2.6 / 4.8 / 2.7 |
| collector | 0 | 0 |

The stubbed rerun replaces `_read_recover`, `_read`, `_exists`, `_scene_files`, `open`, `_is_dir` and `os.listdir` with RAM lookups of what the card returned and runs the real `moy_catalogue.catalogue`; its `icon_rows` figure includes a Python file stub's `read`. The instrumented run (wrappers on every call) reads 7,136 / 2,351 ms; its I/O windows sum to 6,080 / 2,043 ms (they hold the GC pauses that land in them), `json.loads` 134 / 62 ms.

### What the scan reads, by file kind (instrumented run; bytes read are the whole scan's)

| | T-Deck ops | ms | % of I/O | bytes | Guition ops | ms | % | bytes |
|---|---|---|---|---|---|---|---|---|
| `stat` of the cart folder (`_is_dir`) | 87 | 715 | 11.8 | 0 | 46 | 246 | 12.1 | 0 |
| `manifest.json` open + read + close | 261 | 913 | 15.0 | 45,338 | 138 | 323 | 15.8 | 18,027 |
| `stat` of the main script | 87 | 790 | 13.0 | 0 | 46 | 272 | 13.3 | 0 |
| `config.json` (open ok + failed open + read) | 173 | 840 | 13.8 | 1,496 | 112 | 299 | 14.6 | 1,204 |
| `flags.moyflags` (open ok + failed open + read) | 151 | 1,025 | 16.9 | 33,280 | 46 | 276 | 13.5 | 0 |
| `scenes/` listing (failed on 82 of 87 / 41 of 46) | 87 | 816 | 13.4 | 0 | 46 | 280 | 13.7 | 0 |
| `sprites.moygfx` icon: open, failed open, read, close | 263 | 962 | 15.8 | 88,744 | 114 | 335 | 16.4 | 35,336 |
| `listdir` of the carts folder | 1 | 19 | 0.3 | 0 | 1 | 11 | 0.5 | 0 |

207 of the T-Deck's calls (121 of the Guition's) are **failed** opens and listings of files a cart simply does not have: 1,984 ms, 32.6% of the I/O (760 ms, 37.2%). A failed open costs what a successful one does (T-Deck 8.5-11 ms, Guition 6-7 ms): the walk happens before the miss.

Per cart: T-Deck `entry()` median 66.9 ms (33.6 to 222.5; the four carts at 190-223 ms are where the instrumented run's 4 collections landed), 13 file-system calls inside `entry` (8-15; 7 of them path lookups), 2.2 KB read (max 4.5 KB). Guition median 44.3 ms (30.3-54.3), 12 calls (8-13), 283 B read (max 3.2 KB). The 135-byte cart still costs 8 calls.

### The floors

- **One path walk, by position in the folder.** `stat` of a cart folder: T-Deck 3.9 ms for the first folders, **11.9 ms** for the last; opening a manifest 4.8 → 12.8 ms. Guition 3.5 → 6.6 ms, manifest 4.1 → 7.1 ms. The curve is a staircase: **+0.72 ms every 7-8 folders on the T-Deck (+0.55 ms every 7 on the Guition)**, one directory sector hop per step, which is exactly one sector read.
- **One sector.** T-Deck `moy_sd.read(block, buf, 1)`: 621 µs on a hot block, 718 µs on others, 690 µs mean over the scan's real blocks, against 205 µs of wire time at 20 MHz; an 8-sector read is 2.7 ms (0.34 ms/sector); sequential 4 KB reads run 1.5 MB/s, 32 KB reads 1.75 MB/s. A 512-byte file read through the VFS: 731 µs (T-Deck), 549 µs (Guition; 4 KB reads 2.70 ms, 32 KB 19.6 ms).
- **One cart's raw read path** (`open('rb')` + `readinto` a preallocated buffer + `close` of its manifest, no parsing): T-Deck 6.2-8.5 ms (open + close alone 4.7-7.7 ms), Guition 6.2-6.7 ms.
- **The bytes.** 168,858 B on the T-Deck: 0.10 s at the card's sequential rate, 0.23 s one sector at a time. 54,567 B on the Guition: 0.03-0.06 s.
- **The bus.** The scan runs in the blocked frame loop, so no panel flush ever competes with it: zero measured waits on the shared host. The T-Deck's sector (0.62-0.72 ms) is slower than the Guition's (0.55 ms), on different cards and drivers; none of that difference is attributable to sharing.
- **Not the scan's**: covers (the scan never touches them), the seed check (armed boot: T-Deck 1,539 ms, Guition 1,070 ms, before the scan) and `wired` (slim's icon bake and collect, 739 / 536 ms, after it).

### The boot's own figure, and a spread

One armed boot per board (`/mem_census` trace): scan **7,047 ms** of an 11,474 ms boot to `spine done` on the T-Deck (61%), **2,279 ms** of 5,596 ms on the Guition (41%). The live reruns of the same code read 6.24-6.77 s on the T-Deck depending on the heap's state (a warm heap: 0 collections, 6.24-6.47 s; fresh boot: 3 collections, 6.77 s; the armed boot's rerun: 0 collections, 6.77 s); the Guition reads 2.18 s in every state. The card's share is constant (5,229 ms, the same to within 2 ms on all four boots); what moves is the Python side and the heap, 0.3-0.5 s.

### Cheap Python fixes (found, NOT applied; all by measurement on these boards)

I/O-only replays of the whole shelf over the same files and bytes (T-Deck / Guition, 2 reps each, ms; parse and Python unchanged):

| access pattern | T-Deck | Guition | saved vs current |
|---|---|---|---|
| current: stat folder, manifest, stat main, config, flags, `scenes/` listing, sprites (failed ones included) | 5,994 | 1,941 | |
| + `os.ilistdir(root)` for the folder test (no per-cart `stat`) | 5,333 | 1,726 | 0.66 s / 0.22 s |
| + one `listdir(cart)` per cart; existence from the listing; open only the files that exist | 3,686 | 1,153 | 2.31 s / 0.79 s |
| + `os.chdir(cart)` once per cart, relative names (restore the cwd after) | **1,626** | **512** | **4.37 s / 1.43 s** |

1. **Stop walking for files that are not there, and stop walking from the top** (table). Needs care: `os.chdir` is process-wide, so the scan must restore it and nothing else may use relative paths meanwhile; on the replay one cart has `scenes` as a zero-byte *file*, so the listing's type bit is what to test.
2. **Read-through cache of single sectors in the T-Deck's `_NativeSDBlockDev`** (writes invalidate, a remount clears). Prototype as a `moy_sd` proxy, LRU over 1-sector reads, plain `moy_catalogue.catalogue`, same session as a 6.24 s plain scan: 8 entries 8.59 s (it thrashes and collects), 16 entries 3.41 s, **32 entries 2.10 s** (6,892 of 7,578 reads hit, 0 collections, 16 KB), 64 entries 2.19 s. The Guition's card is native `machine.SDCard`, so there is nothing to put it in without a Python wrapper (not measured).
3. **Bind `moy_sd.read` at construction instead of `import moy_sd` per call** in `readblocks`: 676 → 636 µs per call (raw 621), 0.30 s of the T-Deck's scan; a native block device would take the other 0.12 s.
4. **Do not read what the shelf does not need.** `config.json` and `flags.moyflags` cost 840 + 1,025 ms on the T-Deck (31% of the I/O) and the main-script `stat` 790 ms (13%); `flags` is not in `PAYLOADS`, so it stays resident on the shelf (33,280 B), though its consumers I found (`moy_seed.py:166`, `project_store.py:182`) read it per cart at open or seed. Moving it to `load`, and the existence check to open, is a candidate to verify against those consumers, not a measured saving.
5. **The icon is 14-15% of the scan** (open + read of `sprites.moygfx` for 61 of 87 carts, 962 ms) for a launcher tile; baking it beside the manifest at save time would remove that file from the scan. A store-format change, which the no-migrations rule makes a seed bump.

### What this says about sprint 1b

A native store that opens the same files the same way buys at most 7-10% of the scan; 13-19% on the T-Deck if its block device goes native and the scan's garbage leaves the Python heap. Against a 7.05 s / 2.28 s scan that is 0.5-1.3 s / 0.22 s. The lever the profile names is how many sectors a boot reads, and the Python store can take it today (items 1-2: the T-Deck's scan to about 2 s by pattern or by cache, before any C). What a native store would still earn at boot is whatever it adds beyond the pattern: an index it can validate with one directory pass, and a collector with less garbage to stop for.

Not measured: sector counts on the Guition (its card object is native and not reachable from Python without taking the bus), a cache on the Guition, combining items 1 and 2, any change to the seed step (its path-walk pattern is likely the same, 1.5 s / 1.1 s, not profiled).

### nikola-j — 2026-10-06

## Boot shelf scan: the profile's fixes applied, measured on both S3s

Applied on `dev` (worktree `scan-io`, not pushed): `3a0c8623` the scan reads each cart folder from one listing, from inside it · `1a43066b` the T-Deck block device binds `moy_sd` once · `ce7f3a5c` a 32-sector read cache in that device, dropped by every write before it is issued · `6b898dc6` the seed answers "is it there" from one listing and repaints the splash at most every 250 ms · `b3308d25` the store test on littlefs as well as FAT.

3 armed (`lite`) boots per board, median, ms. Before: the images the boards carried (`FIRMWARE_VERSION` 5, this profile's). After: `6b898dc6`. On both boards the boot's whole change is the seed's plus the scan's, to the millisecond, so nothing else moved.

| | T-Deck (87 carts) before | after | Guition S3 (46) before | after |
|---|---|---|---|---|
| seed step (`rd-entry` → `seeded`) | 1,545 | 649 | 1,069 | 626 |
| shelf scan (`seeded` → `carts`) | 7,134 | 1,743 | 2,281 | 796 |
| boot to `spine done` | 11,497 | 5,239 | 5,650 | 3,722 |
| live rescan, warm | 6,690 | 1,267 | 2,268 | 852 |
| card reads in a live rescan (`moy_sd.read`) | 7,478 | 602 | n/a (native card) | n/a |
| distinct blocks read | 542 | 537 | n/a | n/a |

- **Seed.** Half the warm seed was the progress bar: 31 splash repaints cost 492 ms on the T-Deck and 512 ms on the Guition (16 ms each), one per built-in, on boots that write none. A first boot still moves the bar for every cart (each takes ~550 ms to write). The seed then stat'ed each built-in's folder (208 / 156 ms). What is left, live: 173 / 271 ms, almost all of it the version check reading each present built-in's manifest. Removing that read means scanning before seeding and scanning again when the seed writes. Not done.
- **Write path on glass, both boards.** Pushed a five-file cart. Opened it in the Editor and committed code, config and a sprite edit through `project_store`'s commit verbs, which wrote the journal. Rebooted. The shelf came back with the same titles, and the cart's source, config, sprite and flags were intact. The cart runs, and every cart on each store loads whole (0 refused). The test cart was then deleted. `tests/test_store_on_vfs.py` runs the same scan and writes on a real FAT mounted on the cached device, under the board-model MicroPython. Every sector FatFS is handed is compared with the card's, and a cache that skips the drop fails at once. The same file also checks the scan on littlefs.
- **Declined.** Lazy `flags.moyflags` / `config.json`: every consumer reads them on a loaded cart (`project_store._build_flags`, the wallpaper after `rehydrate`), but moving them out of the entry changes the shelf's output, and each now costs about 1 ms per cart that has one. The flags are 33 KB resident on the T-Deck's shelf, which is a heap lever and a separate one. The main-script stat: the listing answers it with no I/O. A cache on the Guition: its card is native `machine.SDCard`, with no Python block device to put one in.
- Board passes on `6b898dc6`: tdeck 42/1/0, guition_s3 44/2/0.

### nikola-j — 2026-10-06

## Sprint 1b: the native store's design (dev, `docs/kernel_store_2026-10.md`)

**File access.** The C store calls the file-system libraries the image already links: oofatfs on a card, littlefs2 on internal flash, POSIX in the browser and on the host. All of it goes through one interface, `moy_vol`.

- **In 1b**, the store uses the VM's own FATFS / lfs2 instance from the mount table, one call at a time.
- **At sprint 3's SD gate**, the kernel mounts its own instance and the store's code does not change.
- **ESP-IDF's VFS is out.** IDF's FatFS and oofatfs both define a global `f_open`, it builds FatFS without relative paths, and it ships no littlefs.

**The order is unchanged.** 1b does not need the SD gate. Sprint 3 must have the kernel own the card before an S3 stops its VM, and own littlefs before sprint 4.

**Probe (scratchpad, 2026-10-06).** oofatfs ran with MicroPython's FAT disk and block-device code, with every VM function made to abort if called. Mount, list, chdir, open, read, write, sync and rename all ran with no VM call; only `f_mkfs` needs the VM.

Sector reads for one 87-cart FAT32 scan:

| access pattern | sector reads |
|---|---|
| full paths | 5,791 |
| one listing per folder, relative opens | 1,221 |
| the same plus a 32-sector cache | 521 |

**Slices**, each landing and board-passed on its own:

0. A second Python carve: the index keyed by (root, folder), only the store building cart paths, `flags` and `cfg` read on `load`, the journal by handle, the seed after the scan.
1. The index on `moy_htab`, with rows in PSRAM.
2. `moy_vol` and `moy_fs` in C, with a host power-cut matrix.
3. The catalogue, the covers' facts, the cart verbs, and #162's id rule.
4. The seed, with #162's built-in rename as its seed bump.
5. Cart loading.
6. The journal (#136's API).
7. Adopt, pack and provenance (#127, #122, #125, #195).

**Shaped for, not built:** #131 and #235.

**Memory gate:** everything the store holds is in PSRAM, adding 0 B of internal SRAM. That is at most 32 KiB resident and 0 B transient at the Player's fit check, plus §6.1's five heap areas.

**Open for the owner:**

- #131's profile model.
- #162's author default and the built-ins' namespace.
- Whether the kernel-owned card volume moves into 1b's tail.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-10-06

**Sprint 2, the board half of the spine: the crash record, the recovery floor and the kernel's entry — gate on glass, all four consoles** (branch `kernel-2b`, on dev `3ef397c`; not pushed)

Commits: `549c4f5` S3 panels' kernel entry points (moy_lcd, moy_axs, `moy_flush_kdrain`) · `332c7e2` P4s' entry points + backlight in moy_dsi · `dcaa03e` the entry, the crash record and the floor (`native/moy_kernel`).

| board | native crash recorded + shown | floor (`kfail vm_start`): crc == host render | RETRY | SAFE |
|---|---|---|---|---|
| tdeck | StoreProhibited, EXCCAUSE 29, EXCVADDR 0, 4-PC backtrace, id `kernel-test`, notice up | `b8bb613e` ✓ | ✓ | ✓ (fill wallpaper) · REPL ✓ |
| guition_s3 | fault (cause 29) ✓; abort keeps "PC 0x…" | `a84f405c` ✓; `kfail heap` → reason=heap ✓ | ✓ | ✓ |
| p4 | Store access fault, MCAUSE 7, MTVAL 0 ✓ | `3198ee5e` ✓ | ✓ | ✓ |
| guition_p4 | MCAUSE 7 ✓ | `63803634` ✓ (270°) | ✓ | ✓, and idle 30 s → SAFE ✓ |

`tools/kernel_gate.py BOARD` re-runs all of it.

**Normal boot, kernel taken vs denied (same tree):**
- reboot→`state`: tdeck 12.72→12.61 s · guition_s3 6.80→6.72 s · p4 10.27→10.27 s · guition_p4 19.07→19.14 s.
- Internal SRAM with WiFi+BLE up (`mem_census sram`): tdeck free 21551→20587 (−964), low-water 20663→19827, DMA free 13835→12903 · guition_s3 free 52355→51611 (−744), largest unchanged.
- Idle desk, fresh boot: p4 274267→272979 (−1288) · guition_s3 93067/93131→92039 (−1028…−1092).
- All within the §6.1 4 KiB share. The four suites' wasm idle guards now subtract `KERNEL_SRAM` per board, as they subtract TF_CARD/EXFAT.

**Board pass** (kernel-2b images): p4 60/1/0 · guition_p4 50/1/1 (`test_the_pointer_is_the_gsl3680`, the known stuck touch) · tdeck 42/1/0 · guition_s3 44/2/0. `make test` 6203 passed; check_docs clean.

**Design corrections** (in `docs/kernel_spine_2026-10.md`):
- the record is 128 B, not 64 (it holds the backtrace and a text);
- the boot-loop guard trips at 4 starts, not 3, so the wallpaper ledger's own 4th recovery boot is not taken from it;
- the floor draws only on a boot no VM ran in: a VM-start failure records and restarts into the floor, and each choice is a restart;
- one module, `native/moy_kernel/`;
- `kinit`/`kpresent` return `esp_err_t`;
- the Guition P4 is 270°;
- at v1.28 the touch poll uses the legacy I2C driver (`i2c_master` aborts the boot beside the port's);
- the ledger stays Python and mirrors its OPEN id.

**Not done:**
- the task-WDT subscribe (#160);
- the Settings diagnostics row;
- the ledger's C twin;
- the stale-handle on-glass check (moy_spine's agent).

### nikola-j — 2026-10-06

**Sprint 1b, slices 1–2 landed in worktree `store-s12` (local commits 5145106c, ff5e07e6, 8f511aa3; not pushed).**

- **Slice 1:** the C index holds the root table (8 roots, LRU eviction) and keeps its rows in PSRAM. It is the default on every board and in the browser (`MOY_INDEX_IMPL=c`). The census snap has a `store` field. The host keeps `runtime/moy_index.py` as the twin and the reference. The first board build had compiled without `ESP_PLATFORM`, so the rows went to internal SRAM, about 4.5 KB on the T-Deck; the wasm idle-SRAM guard caught it, and the binding now detects a board by its `esp_heap_caps.h` header.
- **Slice 2:** `native/moy_store` adds `moy_vol` (oofatfs / littlefs2 / POSIX, borrowed from the mount table under nlr) and `moy_fs` (publish, recover, claim, plain verbs). `runtime/moy_fs.py` delegates to it on every image. On ESP-IDF the FAT calls are weak references, because IDF's fatfs is in the link with the same names.
- **Power-cut matrix:** 1904 cuts (7 sequences × 4 sizes × FAT and littlefs, every block write). With the two fixes below, every cut reads back as the old or the new file, whole. The matrix found two holes the Python store also has, now closed in both:
  - An empty unstamped `.bak` was published as an empty file.
  - On littlefs 2.11, a cut between the two commits of a cross-folder rename drops the source folder's other entries, including the live file. The journal's claim now declines across folders on littlefs and writes its own copy.
- **Sanitizers:** ASan+UBSan seeded fuzz: index 2000 programs, fs 2000. libFuzzer: index 38k runs, fs 20k runs. All clean.
- **Images:**

  | board | app image (B) | change |
  |---|---|---|
  | T-Deck | 3849776 | +9.9 KB against the py index |
  | Guition S3 | 3816944 | — |
  | Waveshare P4 | 4054176 | — |
  | Guition P4 | 4081760 | — |

  Of the T-Deck's growth, moy_store is +7.4 KB and the C index +2.5 KB.
- **On glass:** board pass tdeck 42/1/0, guition_s3 44/2/0. On both cards I pushed a cart, saved code, config and manifest through the commit verbs, and rebooted: the shelf count, title, code and config all came back intact. Boot time to "spine done": T-Deck 4.99 s, Guition S3 3.44 s.
- **Not started:** slices 3–8 (catalogue + `moy_json`, seed + #162 rename, load, journal + #136, adopt/pack/provenance, the owned card volume).

### nikola-j — 2026-10-06

Sprint 2 close-out landed on dev (ba89cfa3); store slices 1-2 landed before it (4323c9db). Nothing pushed.

**Spine flip, app partition py -> c:** tdeck 3846928 -> 3855232 (+8304), guition_s3 3815184 -> 3823280 (+8096), p4 4048576 -> 4059840 (+11264), guition_p4 4076192 -> 4087440 (+11248). All flash text; .dram0/.iram0 byte-identical. Native spine allocator moved from internal SRAM to PSRAM (was costing ~1.8 KB internal and 4 KB of largest block); guition_p4 fresh boot 185371 free / 94208 largest, same as the py twin.

**Stale handles:** `kstale ok impl=native` on all four consoles.

**Watchdog (#160):** 15 s task_wdt. kernel_gate.py crash/hang/floor/safe ok on tdeck, guition_s3, p4, guition_p4. guition_p4 suite worst frame gap 1504 ms. The four-board pass caught a raw 4.2 MB upload over the Waveshare's 2 Mbaud link dying at 2.79 MB (about 14 s in, under the 15 s watchdog, unfed); the upload now feeds it per window and the test passes.

**Four-board pass (pre-fix):** tdeck 43/1/0, guition_s3 45/2/0, p4 60/1/1 (the upload above), guition_p4 52/1/0.

**Store slices 1-2:** native index (PSRAM rows) and moy_vol/moy_fs on every image. Power-cut matrix 1904 cuts pass; it closed two holes the Python store shared (unstamped empty backup published; littlefs cross-folder rename cut mid-way drops siblings). Boot to spine-done tdeck 4.99 s, guition_s3 3.44 s; tdeck image +9.9 KB.

### nikola-j — 2026-10-06

**Store slices 3–8 in C** (worktree `store-s38`, not on dev; images built from `abcb7641` + two PSRAM fixes, 2026-10-06):

| | T-Deck | Guition S3 |
|---|---|---|
| boot to `spine done`, warm, card store (slice 2) | **4.39 s** (4.99 s), 88 carts | **3.34 s** (3.44 s), 47 carts |
| gc `mem_alloc` at `spine done` | 647,264 B | 575,328 B |
| internal SRAM free at the idle desk, fresh boot (dev `ba89cfa3` same board) | 119,283 (118,575) | 91,123 (91,719) |
| app image (dev `ba89cfa3`) | 3,948,000 B (3,884,832), 1,294,880 headroom | 3,917,328 B (3,851,888), 1,325,552 headroom |
| card volume cache after boot (reads / hits / handed) | 1,031 / 3,227 / 4,522 | 307 / 921 / 1,305 |

- The idle-desk wasm guard (`WASM_IDLE_FREE_COST_MAX` 2048) fails on dev `ba89cfa3` itself on the T-Deck (118,575 free against a 120,807 baseline); this tree reads 708 B above dev there. The Guition S3 reads 596 B below dev: the card's 512 B DMA bounce, which `moy_sd` now holds there too.
- Board pass (`tdeck guition_s3`): 42/1/1 and 44/2/1, the one failure on each that guard.
- On glass, both: a pushed cart, code committed through the Editor (`save_code` True) and config through `commit_config`, reboot: source, config and 5 journal entries back; the bare built-ins swept once (gen 5) and seeded as `moybyte.<slug>.moy`; Doom ran 5 boots of 5 on the Guition S3 (`fit`, 477–481 frames each).

### nikola-j — 2026-10-07

**Sprint 1b closed: the P4s' cards on the kernel's volume, and the gate's numbers** (worktree `store-p4`, commits `16d15a0a`, `3e70709d`, `d726157f` over dev `643ab974`, not on dev)

Both P4s now mount the store's own card volume (`moy_store.card`, the kernel FATFS and 32-sector read cache) over `moy_sd.mmc` on SDMMC slot 0, brought up once and never torn down; each transfer's bounce is cache-aligned PSRAM there (the P4's SDMMC DMA reaches it). The cache moved to `moy_cache.c` and now sits under `fuzz_fs`'s RAM card with every hit checked against the card, so the power-cut matrix covers it.

Cold boot shelf scan, 3 armed boots each (identical within 1 ms), machine.SDCard → card volume:

| | scan (`rd-entry`→`scanned`) | store step (`inputs`→`store`) | boot to `spine done` | internal SRAM free at launcher |
|---|---|---|---|---|
| Waveshare P4 (44 carts) | 315 → 202 ms | 424 → 312 | 4,279 → 4,279 | 272,915 → 272,915 |
| Guition P4 (44 carts) | 399 → 230 ms | 541 → 364 | 16,051 → 15,869 | 185,311 → 185,299 |

Commit through the Editor (`save_code`), reboot, source back: pass on both P4s (probe cart removed afterwards).

**Heap after boot** (§6.1 bound: the five areas of dev `39b7186`), at the launcher on the census's stores: T-Deck 5 areas / 1,048,476 B held (bound 1,048,676), Guition S3 5 / 1,048,408 (1,048,604), Waveshare P4 5 / 1,048,396 (1,048,400), Guition P4 5 / 1,048,460 (1,048,472). Pass on all four.

**Doom, fresh Guition S3, 5 boots** (`mem_census fresh`, on its card, 47 carts): loaded 5 of 5 (478–479 frames); fit check 6,062,152 / 6,029,312 B free / largest on every boot, against the 4 MiB / 3 MiB threshold.

**Guition S3 wasm idle guard:** the card volume's remaining internal SRAM (SPI3 bus and sdspi structs) is 1,804 B (same tree with and without the volume, fresh boots: 91,747 vs 93,551 free); the baseline now subtracts it as `CARD_SRAM`, so the guard's margin is ~1.8 KB instead of 20 B. `WASM_IDLE_FREE_COST_MAX` unchanged.

Images: Waveshare P4 2,063,568 B headroom, Guition P4 2,091,280, T-Deck 1,290,896, Guition S3 1,249,472.

Board passes: p4 61/1/0, guition_p4 51/1/1 (`test_the_pointer_is_the_gsl3680`, the touch chip's known power-cycle state), tdeck 43/1/0, guition_s3 45/2/0. `make test` (6227 passed), `check_docs` and `preflight --web` green.

### nikola-j — 2026-10-07

**Kernel state and leftovers (2026-10-07).** Decisions are in the docs: `docs/kernel_survival_2026-10.md` §13 (the owner's sprint 3 answers; #126 dropped) and `docs/native_kernel_2026-09.md` §6 (from sprint 4 the carve folds into the crossing pass). The full-plan-vs-option-2 scope stays open until before sprint 5.

Done: sprint 0, 1a (C), 2 (spine), 1b (store), sprint 3's design and carve.
Running: sprint 3 pass 1, the glass.
Next: pass 2 (input ∥ audio ∥ links + internal volumes), then pass 3 (frame tail).

Store, later:
- the shelf's rows in C
- `create` in C
- cover generation
- provenance under `moybyte.*`
- the Settings author field, and the browser's imports reading it

Side work:
- [ ] delete `tools/patch_sdcard_runs.py` (no board uses `machine.SDCard`; the Guition S3 still applies it)
- [ ] the P4 suites' `TF_CARD_SRAM` comments describe the old SD driver
- [ ] `test_paint_app.py::test_a_backdrop_that_already_fits_the_screen_takes_no_resample` fails sometimes under the full run
- [ ] the Python `CrashGuard` class is still frozen into board images (needs a file split)
- [ ] `py --exec` does not keep `ws._g` between calls
- [ ] the P4 `malloc_dma` scratch only grows
- [ ] Guition P4 boot is about 16 s, cause unknown
- [ ] manifests `create` writes on a board come out in MicroPython's key order
- [ ] #66 may name fixtures by their old folders (`platformer`, `scroll_demo`)

Known effects of the #162 rename, no migration by design:
- a returning browser can show built-ins twice until its site data is cleared
- the Zero's old store reads its vendor fields as absent until re-provisioned

Hardware: the Guition P4's touch chip needs a power cycle (`test_the_pointer_is_the_gsl3680`).

### nikola-j — 2026-10-07

**Sprint 3 pass 1, the glass** — on worktree branch `glass` at 8cea65c0 (not on dev, nothing pushed): canvas/buffer/surface/owner rows in C (`native/moy_glass`), present in C on the three compositor kinds, the VM teardown fences the glass, `kstop`.

**Gates**
- host: `make test JOBS=8` 6246 passed / 0 failed; `tools/preflight.sh --web` green (wasm rebuilt in the pinned container; the loop survival trace's hang fixed — its driver polled beside a GIL-less thread).
- board pass at tip 8cea65c0: tdeck 43/1/0 · guition_s3 45/2/0 · p4 61/1/0 · guition_p4 51/1/1 (the known gsl3680) — dev's counts. P4 underruns 0 on both.
- draw gates, `p4_cart_bench` median µs/op glass vs dev 82144715, fresh boot: T-Deck rect 1.00 · rectb 1.00 · print 1.00 · pix 1.04 · spr 1.03; Guition S3 rect 1.00 · rectb 1.00 · print 1.03 · pix 1.04 · spr 1.00. Non-gate verbs 0.6–1.2x, noise-class; every phase p50 equal. (A full DeviceCanvas class map — 73/73 after the lanes went — made every canvas store probe the whole map: oval_p 1.22x until the classes were padded; now 0.95x.)
- uncapped roster + stage meters, glass/dev: T-Deck Sky Run 62/61 · Hop Quest 61/61 · Star Catcher 62/62 · Brick Siege 52/54 · Brick Siege Lua 54/55 · Sakura Lua 56/56 · Bullet Storm 55/55 · Coin Quest 62/62 · Jet Teapot 21/21; Guition S3 59/59 · 57/57 · 62/62 · 49.5/50 · 52.5/52 · 60/60 · 52.5/52 · 67/67 · 21/21. Stage ms equal within 1 (Jet Teapot render 40 vs 36 on the T-Deck).
- #58 desk/drag medians (ms), glass/dev: P4 picker drag 32/32 · settings scroll 16/15 · window drag 46/45 · app drag 9/9 · library 35/35; Guition P4 57/57 · 21/21 · 77/78 · 14/14 · 76/76.
- cycle set (Sky Run, Hop Quest, a scaled 128×128 Lua cart, Sakura Lua 320×240), 20 rounds: PSRAM free/largest flat to the byte on both S3s (T-Deck 5,378,520/3,932,160; Guition S3 4,601,480/4,063,232); HEAP-origin rows 0, evictions 0, owners 0 at the launcher.
- Doom after the scripted session, glass/dev free·largest: T-Deck 5.34·4.85 / 4.97·4.59 MB; Guition S3 4.54·4.46 / 4.21·4.19 MB; runs on both.
- boot reboot→state, glass/dev: T-Deck 6.31/6.36 s · Guition S3 5.90/5.93 s; P4 10.03 s · Guition P4 19.12 s (sprint 2: 10.27 · 19.14).
- internal SRAM: link map +56 B .dram0.bss (S3s) / +48 (P4s), .iram0/.dram0.data unchanged; KERNEL_SRAM updated. P4 idle 272,947 (−32 vs sprint 2) / largest 188,416; radios up 271,391, low-water 270,439. Guition P4 185,307 (−64) / 94,208; radios up 183,691 / 182,155.
- `kstop 3` on all four consoles: the console comes back each time; heaps after resets 2 and 3 identical on the T-Deck and both P4s; the Guition S3's internal free after each reset drifts 32–36 B (99,595 → 99,559 → 99,527).
- image headroom: tdeck 1188 KB (dev 1208) · guition_s3 1228 (1252) · p4 2018 (2032) · guition_p4 1991 (2005).
- the Zero: built, 217 KB headroom (dev 225 KB) — BOTH under the 256 KiB floor; the −7.8 KB is the baked browser bundle (wasm.gz +7,779 B, the web build now takes moy_glass). Not flashed or queried this pass.

**Not in this pass** (next): §3.5's remaining deletions — `device/p4_canvas.py`'s PPA composite into C, `runtime/palette.py`, `firmware/web_runner/web_canvas.py`, `runtime/moyhost_gfx.c`; §3.6 (#126's screenshot) skipped by the brief.

### nikola-j — 2026-10-07

**Sprint 3 pass 2, links — first landing** (worktree branch `links`, 10fae64c + 8ecf490a; not on dev)

Landed: `native/moy_net` (HTTP head parser/response head, sync batch envelope, WiFi credential rules; usermod + `runtime/net_binding.py` + `fuzz_net.c`), twin `runtime/moy_net.py` deleted. ESP-NOW owner `moy_link.c` (`moy_net.Link`): the one recv callback latches whole records into a PSRAM ring under a spinlock; `MICROPY_PY_ESPNOW` 0 on the four consoles; the modespnow ring-race patch deleted. The Zero takes `moy_kernel` (serial-only floor, SAFE after 30 s) and `moy_net`.

- Board pass (my images): tdeck 43/1/0, guition_s3 45/2/0, p4 61/1/0, guition_p4 51/1/1 (`test_the_pointer_is_the_gsl3680`), same as dev. Headroom: tdeck 1189 KB, guition_s3 1229 KB, p4 2017 KB, guition_p4 1990 KB.
- Zero: 2,661,056 → 2,670,304 B (moy_net 1,312 B, moy_kernel + rebuilt bundle the rest); headroom 484,672 → 475,424 B vs the 262,144 B floor. Boots under the kernel entry, `GET /carts.json?pin=9804` 200, sync write (ok 2) + delete (ok 1) round trip. Left serving.
- Link, P4 → Guition S3 broadcast, 16-byte frames, sender paced on the C6 shim's NO_MEM: 196/200 and 195/200; Guition S3 drained 158 + 42 counted drops of a 200 × 200-byte burst with no reader (ring 32,768 B, peak 32,706). Ctrl-D on the Guition S3: link still up, ring kept taking frames with no Python.
- Internal statics: +40 B (moy_link: 28 .bss + 8 .data + 4 .bss), no IRAM; KERNEL_SRAM +40 on all four suites. heap_caps internal (free/largest/low-water), STA up unassociated + link up: Guition S3 47,479 / 30,720 / 22,771; P4 256,215 / 163,840 / 240,995; Guition P4 183,155 / 90,112 / 158,655. DMA-capable not read (the `esp32` module has no DMA cap).
- Boot, reboot→`state` by `tools/board.py reboot` wall clock: Guition S3 5.33 s, P4 9.33 s, Guition P4 18.43 s (cafae3a2: 5.90 / 10.03 / 19.12). T-Deck not re-timed: another pass-2 agent re-flashed it after my pass.
- Not run on consoles: no board has saved WiFi credentials, so connect under a lease, the webhost, a console sync, Get Carts and the OTA check were not reachable from this bench.
- Host: `make test` + `tools/preflight.sh --web` green; links trace green on CPython, unix MP, the 32-bit model and the native spine.

Not crossed yet: the WiFi driver, the HTTP listener/webhost/sync apply, the OTA and C6 updaters, the web-console switch, the Zero's modules, the kernel littlefs VFS type.

### nikola-j — 2026-10-07

**Sprint 3 pass 2, links — second landing** (branch `links`: ee21a2c8, 9bb3a413 on dev 8ecf490a; not on dev)

The WiFi driver is the kernel's on the four consoles: `native/moy_net/moy_wifi.c` (`MOY_NET_WIFI`), started/stopped by the spine's lease through `device_wifi.KernelWlan`; Python no longer constructs the port's `network.WLAN` on a console (the Zero keeps it for its setup AP). The station outlives a soft reset; a new VM puts it down unless the kernel's ESP-NOW link rides it.

- Board pass at ee21a2c8: tdeck 43/1/0, guition_s3 46/1/0 (the sync push test now runs), p4 61/1/0, guition_p4 51/1/1 (`test_the_pointer_is_the_gsl3680`). Headroom 1186 / 1227 / 2014 / 1987 KB.
- On glass under a lease: the kernel station associated with a DHCP address on all four (P4s through esp_wifi_remote; the Guition P4 past the 4 s poll), scans 4–10 networks.
- T-Deck: webhost served the baked console (200, 24,462 B), `carts.json` (200) and a sync write (ok 2) + delete (ok 1); Get Carts listed the index (3 carts) and installed Jet Teapot after a REMOVE; OTA: a canned unsigned manifest on the LAN was fetched, `offers` True, `verify_manifest` False (refused), and the real stable channel check returned v12 0.14.1 with no error; nothing installed.
- Ctrl-D: with no holder the radio went down; with the link up, radio and link stayed (twice). The Python webhost does not survive a Ctrl-D (it is not crossed).
- Internal statics: moy_wifi +56 B (s_st 44, s_latch 8, s_want 4); KERNEL_SRAM +56 on the four suites.
- Zero untouched since landing 1 (475,424 B headroom), serving.
- `make test`, check_docs and `tools/preflight.sh --web` green.

Not crossed: the HTTP listener + webhost + sync apply, the OTA/C6 updaters + floor `update`, the web-console switch, the Zero's modules, the kernel littlefs VFS type.

### nikola-j — 2026-10-07

**Sprint 3 pass 2, audio**: on worktree branch `audio` at 443167b9, rebased on dev 8ecf490a. Not landed and not pushed.

**Gates**
- host: `make test JOBS=8` 6193 passed, 0 failed. `tools/preflight.sh --web` green. `test_audio_parity` bit-identical across the binding and the desktop MicroPython. The session trace (two sessions, one focused, the muted one's verbs leave the mix silent, the drain makes one kernel call per queued op) matches on CPython, the desktop MicroPython and the board model.
- board pass at 443167b9: tdeck 43/1/0, guition_s3 46/1/0, p4 61/1/0, guition_p4 51/1/1 (the known gsl3680).
- AUDIORATE, 30 s of music with a Lua cart running (bound: cum within ±0.001):
  - T-Deck: cum 0.9997–1.0001, seam 1.0000, under 0, lockw 0.
  - Waveshare P4 (ES8311): cum 0.9991–1.0004, ending 1.0000, seam 1.0000, under 0, lockw 0.
- bank swaps: 20 swaps of a 64×64 bank on an unfocused session while music plays.
  - parse max 6.2 ms (P4) and 11.8 ms (T-Deck), outside the lock; lock held at most 29 µs (P4) and 193 µs (T-Deck).
  - feeder lock wait 0, underruns 0, seam 1.0000 on both.
- hush mid-music: `loud_at == hush_at` (no non-zero frame after it), active 0, seam unchanged, on the P4. The T-Deck sits at volume 0, so its mix is silent and the check reads nothing there.
- sfx through the Lua drain: verb to first mixed chunk max 22.7 ms (P4) and 21.9 ms (T-Deck), plus the 6×512-frame DMA ring, about 139 ms.
- ES8311, Waveshare P4: `codec()` = chip id 0x8311 with 0 of 23 registers reading back differently, and the I2S DMA delivering at rate as above.
  - Measured on the image that added the codec to the bus at boot (bad801be + e307e208).
  - That boot add split the Waveshare's idle largest internal block from 188,416 to 172,032 B, and free dropped by 452 B (wasm idle guard red). 443167b9 adds the codec at the first start instead.
  - On dev the P4 touch is still on machine.I2C, so `start()` now answers `(FAILED, 'the I2C bus would not take the ES8311')` until the input pass puts the touch on moy_bus. **Re-run the P4 audio gate after input lands.** The Guition P4's audio has not been measured.
- lazy start at the idle desk, fresh boot: output NONE.
  - T-Deck: free 128,275 B, largest 86,016 B.
  - P4: free 272,751 B (pass 1: 272,947), largest 188,416 B (unchanged).
  - Guition P4: free 185,027 B (pass 1: 185,307).
- link map against cafae3a2, .dram0.data+.bss:
  - T-Deck −9,824 B: the 10 KB `s_audio` static is now per-session PSRAM.
  - P4 +304 B, Guition P4 +288 B. .iram0 unchanged.
  - KERNEL_SRAM is updated on all three suites.
- headroom: tdeck 1190 KB, guition_s3 1230, p4 1993, guition_p4 1966.
- boot, `board.py reboot` wall time to state: T-Deck 5.68 s, Guition S3 5.33, P4 9.33, Guition P4 18.38. I cannot confirm that pass 1's figures used the same method.

**Found:** ESP_PLATFORM is not defined for usermod sources on the esp32 port.
- moy_bus.c was stubbed on every board. The input pass carries the same `__has_include` guard, and this branch takes it.
- `moy_crash.c`'s `MOY_CRASH_IRAM` is empty for the same reason, so the panic path is not in IRAM. Not fixed here.

### nikola-j — 2026-10-07

Sprint 3 pass 2, links crossing 1 (the webhost, its listener and the sync apply in C), worktree links2 commit 9829209e (not on dev).

- On glass, Guition S3: the baked console served (/ 24 KB in 0.19 s, micropython.wasm 803 KB in 0.59 s). A 218-file, 1.06 MB card-store pull of carts.json took 1.47-1.62 s across five runs (in Python it was 11-41 s). A sync write and dc round trip went through, with the shelf following. After a Ctrl-D the webhost was still serving: the new VM adopted it, took the `web` lease and parked the glass.
- Boot, reboot to `state`: Guition S3 5.35 s (5.33 s before), Guition P4 18.53 s (18.43 s before).
- Internal SRAM: KERNEL_SRAM is +4 B (the webhost's state pointer, .bss by the link map); its state and buffers are PSRAM. Guition S3 heapcaps sram free/largest/low-water: 95851/55296/89083 idle, 51423/31744/51279 with the radio held.
- Board passes: tdeck 43/1/0, p4 61/1/0, guition_p4 51/1/1 (test_the_pointer_is_the_gsl3680). guition_s3 was 42/2/3: from 16:10, no board would associate (S3s: reason 204/8, Guition P4: none), the T-Deck included on another agent's image. test_sync_push skipped, and the `web` word's ensure_online then blocked the frame past the task watchdog (a WDT reset). This was already true of the Python start.
- Host: make test, check_docs and preflight --web are green, and the links trace holds on CPython and the desktop MicroPython.

### nikola-j — 2026-10-07

**Sprint 3 pass 2: input crossing** (worktree `input`, branch `input` at fea6e416 on dev 53353bff; not landed)

Board pass at fea6e416: tdeck 43/1/0, guition_s3 46/1/0, p4 61/1/0, guition_p4 51/1/1 (the known gsl3680 pointer test).

**P4 audio gate, both P4s.** Touch is now on moy_bus, so the ES8311 joins at the first start. Measured over 35 s of looping music under Brick Siege Lua:

| | P4 | Guition P4 |
|---|---|---|
| `start()` | RUNNING | RUNNING |
| `codec()` | 0x8311, 0 of 23 registers differ | 0x8311, 0 of 23 registers differ |
| cumulative ratio | 1.0000 | 1.0000 |
| `seam=` | 1.0000 | 1.0000 |
| underruns | 0 | 0 |
| hush at the desk | `loud_at == hush_at`, about 80k silent frames after | same |

This is the Guition P4's first audio measurement. Both P4s and the T-Deck were left at `vol 0`.

**Soft reset.** I ran `kstop` 10 times and then 5 times on the T-Deck. The input task kept running: the keyboard poller's count kept climbing, and the stack low-water stayed at 1284–1292 of 2560 B. Heaps were identical every cycle.
- Found and fixed: a soft reset re-initialises the heap but leaves registered root pointers alone. The cached `kernel()` wrapper therefore pointed into the new heap, and the console fell to the floor.
- The fix: the VM service now clears input's roots after `mp_init`, and a host test guards it.
- No BLE HID keyboard was in range, so the bonded-keyboard Ctrl-D check did not run. Typing and rolling by hand also did not run.

**Internal SRAM, heap_caps (free / largest / low-water), fresh boot:**

| board | idle int | idle dma | WiFi+BLE up int | WiFi+BLE up dma |
|---|---|---|---|---|
| T-Deck | 130231 / 90112 / 114083 | 122515 / 90112 / 106367 | 40395 / 31744 / 40315 | 32679 / 31744 / 32599 |
| Guition S3 | 92511 / 51200 / 85743 | 84795 / 51200 / 78027 | 52355 / 31744 / 52355 | 44639 / 31744 / 44639 |
| P4 | 320539 / 204800 / 278623 | 288051 / 204800 / 246135 | 280559 / 188416 / 279551 | 248071 / 188416 / 247063 |
| Guition P4 | 232859 / 126976 / 190923 | 196311 / 126976 / 154375 | 193215 / 102400 / 192223 | 156667 / 102400 / 155675 |

The T-Deck's largest DMA block is 90112 idle and 31744 with both radios up.

KERNEL_SRAM grows by these amounts on top of WiFi and audio:
- T-Deck +1180 B by the link map: .dram0.bss +1256, .data −128, .iram0 +52.
- Guition S3 +1024 B by the link map.
- Both P4s +1455 B by object sizes.

**Boot**, from `board.py reboot` to `state` (cafae3a2 in brackets):

| board | now | cafae3a2 |
|---|---|---|
| T-Deck | 6.16 s | 6.31 s |
| Guition S3 | 6.02 s | 5.90 s |
| P4 | 10.03 s | 10.03 s |
| Guition P4 | 19.22 s | 19.12 s |

**Host.** `make test JOBS=8` exits 0 (6143 passed). `tools/preflight.sh --web` is green.

**Seen in passing, not from input:** on dev+links, the Guition S3's `web` with no reachable WiFi trips the task watchdog. `ensure_online` waits 12 s without feeding it, and that reset fails the S3 suite's last three tests. The links2 pass hit it too, while the network was refusing associations.

### nikola-j — 2026-10-07

Follow-up on links crossing 1 (worktree `links2`, rebased onto dev fea6e416, now 4b65cec0 0238d848 6848fde6, not on dev).

The association failure was the kernel WiFi driver, not the router. The DISCONNECTED handler called `esp_wifi_connect()` immediately. On the P4 the leave caused by a connect's own disconnect crosses to the C6 after the new connect starts, so the immediate retry broke that attempt, and the station sat at reason 8 with no further event. After the access point moved channel, every console got stuck this way. Losses now retry from an esp_timer (0.5 s doubling to 8 s, reset when an address arrives). Both Guition boards associate from autoconnect and through repeated reconnects. `moy_ota.keep_alive` now feeds an armed watchdog through the link wait, so `web` with no network no longer resets the S3.

- Passes: tdeck 43/1/0, guition_s3 46/1/0, p4 61/1/0, guition_p4 51/1/1 (gsl3680).
- Get Carts over HTTPS (index, then teapot.moy installed and removed): Guition S3 index 445 ms, install 3.9 s; Guition P4 519 ms, 5.0 s.
- OTA, nothing installed:
  - an unsigned canned manifest is refused with "unsigned update" on both boards;
  - the real stable channel offers v12 / 0.14.1.
- Ctrl-D:
  - Guition S3: the link stays active, and the webhost serves the store pull with the `web` lease held;
  - Guition P4: the webhost survives. Its factory C6 has no ESP-NOW.
- Pulls: Guition P4 carts.json is 905 KB in 0.76 s. Guition S3 is 1.06 MB in 1.53 s; dev's Python webhost on the same board took 6.16 s.
- Guition S3 internal DMA low-water across a micropython.wasm download: 487 B with the C webhost, 383 B with dev's Python one. That is the WiFi TX queue, not a regression.
- After an HTTPS Get Carts install on the same boot, sram/dma low-water reads 95/91 B. That is the TLS download path, untouched by this crossing.
- Boot to `state`: Guition S3 5.35 s, Guition P4 18.53 s.
- KERNEL_SRAM: +4 (webhost) and +5 (WiFi retry timer handle and backoff).

### nikola-j — 2026-10-08

**Sprint 3 pass 2, links and internal volumes, crossings 2–5** (worktree `links3`, 4 commits on dev f9def495, not landed: 0f342b05, f2bbd23f, bcd8c1f6, 5cf76aa1)

- **2. Updater, HTTP(S) client, C6 updater, floor `update`** → `native/moy_net/moy_ota.c`. The real stable manifest was read and verified on all four consoles, and the canned unsigned one was refused. C6 check: Waveshare P4 `uptodate` (shim v2), Guition P4 `nopublish`. The floor's `update` with no VM (`kernel_gate.py BOARD update`) reached `offers version=12` on all four. HTTPS download peak internal SRAM on the Guition S3, 786 KB from GitHub: 22.6 KB → 4.7 KB (DMA 16.5 → 4.7 KB) with mbedtls in PSRAM. Found on glass: newlib-nano has no `%lld`, so the canonical text is built by hand. Every console now checks it on glass.
- **3. Web-console switch** → `moy_webconsole.c`. Toggle on returns in 6 ms (S3s) / ~200 ms (P4s) and parks once the link joins. Ctrl-D while serving is adopted, and `/sync` answers across it. Turning it off leaves the Guition P4 at `['launcher','desk']` (fixed).
- **4. Zero** → kernel WiFi (STA, setup AP, mDNS), `/gpio` in C over `MOY_NET_GPIO_PINS`, portal DNS in C. `moy_webserver.py` and `zero_gpio.py` deleted. Zero built, flashed, serving, with carts.json (pin 9804) and a sync write/delete round trip. **Headroom 475,424 → 420,304 B** (floor 262,144).
- **5. Internal flash** → `native/moy_store/moy_kvfs.c` (kernel `lfs2_t` + `KVfs` at `/`). Store listings were byte-identical before and after the flash on all four consoles. Write/read, reboot and soft reset all pass. On the Zero, carts.json's hash was unchanged and a sync write survived a reboot.
- **Passes** on the crossing-5 images: tdeck 44/1/0, guition_s3 47/1/0, p4 60/1/0, guition_p4 52/1/1 (the known gsl3680). Each count includes the new shared kernel-verifier check. The kernel-volume check, added after, passed on its own on all four.
- **KERNEL_SRAM** +54 B .bss (ota 20, port 17, wifi +5, webconsole 4, dns 4, kvfs 4).
- **Boot to `state`:** GS3 5.38 s (5.30 after crossing 2; 5.35 baseline), T-Deck 4.00, P4 9.34, GP4 18.16.
- **Images:** GS3 1,203,712 B headroom, T-Deck 1,163,568, P4 1,979,136, GP4 1,953,376.
- **Left:** the kernel's plain web-console screen (loop task, §7); the floor's `update` from a card image (needs the card volume below the VM); the feeder pause during internal-flash writes; GS3 boot +30 ms.

### nikola-j — 2026-10-08

**Sprint 3 pass 3, the frame tail — worktree branch `tail` (c24abcf1 · af0eb769 · e916fd87 · 55d6c08c · 326a147f), not on dev.**

The frame is `native/moy_kernel/moy_loop.c` on every tier: boards run it as the VM task's outermost frame after `main.py` registers three root-pointer upcalls and returns; the host and the browser step its driver tier from `ConsoleDriver.frame`. Landed: pump, stage meters, idle ladder (`moy_idle.c`, Settings rows, saver = cover cycle / desk wallpaper), PERF writer (`moy_perf.c`), dev-channel reader + kernel words `power`/`bl`/`quit` + gestures (`moy_devch.c`), OTA confirm in C, the loop task over the soft-reset window with the plain web-console screen, the feeder's pause for internal-flash writes. `runtime/frame_loop.py` deleted.

- **Passes** (this tree): tdeck 48/1/0 · guition_s3 51/1/0 · p4 64/1/0 · guition_p4 56/1/1 (`test_the_pointer_is_the_gsl3680`, known). New checks on all four: quiet frame = 3/0/0/0 upcalls (console/app/driver/service); saver arrives and its wake repaints; 10 internal-flash commits under a running cart, feeder timeouts/errs unchanged, underruns 0 — longest commit T-Deck 74 ms · Guition S3 261 · P4 682 · Guition P4 687. `make test` 6094 passed; `preflight.sh --web` green.
- **Uncapped roster, this/dev same morning (fps):** T-Deck Sky Run 61.3/61.4 · Hop 61.2/61.4 · Star 61.4/61.6 · Brick 60.5/59.9 · Brick Lua 60.6/59.8 · Sakura 61.1/60.1 · Bullet 61.4/61.4 · Coin 61.3/61.4 · Jet 21.4/21.1. Guition S3 63.5/62.0 · 61.0/59.3 · 62.5/62.4 · 52.4/51.0 · 56.2/54.0 · 64.1/62.1 · 55.2/52.9 · 67.6/69.2 · 21.6/21.1.
- **Bench** µs/op within noise on T-Deck, Guition S3, P4; phase p50 equal or 1–3 ms better (T-Deck float 42/44, logic 23/24, ray 70/73; P4 float 33/35, logic 20/22, ray 47/49).
- **#58 desk/drag medians ms, this/dev:** P4 picker 32/32 · settings 15/15 · window 46/45 · app 9/9 · library 35/34; Guition P4 58/57 · 21/21 · 77/77 · 15/13 · 77/75. Underruns 0.
- **Boot, `board.py reboot`→state, this/dev same session:** T-Deck 4.35/4.35 s · P4 10.34/10.34 · Guition P4 18.50/18.47 · Guition S3 5.38.
- **Internal SRAM:** T-Deck `.dram0.data` +160 `.bss` +232, IRAM 0 (Guition S3 +160/+240); idle free vs dev fresh boot −392 B T-Deck · −488 Guition S3 · −756 P4 · −432 Guition P4, `KERNEL_SRAM` updated. Loop task 4,456 B internal only while no VM runs (kstop after-lines).
- **kstop 100:** T-Deck, P4, Guition P4 flat. **Guition S3 loses 46,456 B PSRAM per soft reset — dev 5cf76aa1 too** (kstop 4 on both images); the boot runs out (`MemoryError 76801`) after a few dozen cycles. Pre-existing; not closed here.
- **Zero:** headroom 408,464 B (from 420,304), serving `/carts.json`.

**Left for sprint 4 / a follow-up:** kernel logo before the VM (`moy_boot.c`), the HUD and the diag ring/HITCH/LOOP in C (the T-Deck diag is still Python inside the frame upcall), the rest of the kernel words (`heapcaps`, `vol`, `kstop`, …) in C, a dimmable backlight (no console's light takes a level, so the DIM rung is absent), the board glue into board.toml, and the Guition S3 PSRAM leak above.

### nikola-j — 2026-10-08

**Sprint 3 close-out** — worktree branch `s3close` (15fe40a6..aa57b34a on dev 326a147f), not on dev, nothing pushed.

- **Guition S3 PSRAM leak, root cause:** a heap walk across `kstop` cycles showed two new PSRAM blocks per soft reset, a cover's PNG bytes (7,536 B) and `cover_png`'s decode scratch (38,912 B): `moy_alloc.alloc` buffers the cover cache held when the VM ended. The registry is a static list that outlived the VM (its two 12 B nodes were the 32–36 B internal drift). The teardown now frees every live node after `gc_sweep_all` (15fe40a6). Guard: a host pin on the call's place and `kstop 20` on every console's suite. `kstop 20` after the fix, PSRAM free/largest from cycle 2: T-Deck 7,749,000/6,291,456 · Guition S3 7,484,476(+8)/5,373,952 · P4 29,482,168/20,447,232 · Guition P4 26,991,812/15,466,496. Cycle 1 is 153,604 B lower on all four (a buffer the suite's session left, given back by the next VM).
- **T-Deck largest internal block 90,112 → 94,208 B:** one contiguous free run of 94,160 B, 48 B under TLSF's 94,208 B class, behind dozens of 16 B internal registry nodes. The nodes are PSRAM now (7e99da45): 94,208 B on three fresh boots.
- **Heapcaps, WiFi + BLE up** (free / largest / low-water): T-Deck internal 39,955 / 31,744 / 39,867, DMA 32,239 / 31,744 / 32,151. Guition S3 internal 52,119 / 31,744 / 52,119, DMA 44,403 / 31,744 / 44,403.
- **First light** (5023566d): `moy_boot.c` draws the logo before any VM (the T-Deck lights at 435 ms). A host test holds it equal to `draw_splash` on all four screens.
- **Kernel words in C:** `heapcaps`, `mem`, `kstop`, `hush` (`moy_loop_board.c`).
- **HITCH/LOOP in C** (defc6927): built from the stage meters; no stage prints -1. Dev's T-Deck printed `HITCH frame=142ms kbd=-1 inp=-1 sb=-1 ws=-1`.
- **KERNEL_SRAM** (idle internal vs dev, fresh boots): T-Deck +92 B, Guition S3 +488, P4 +312, Guition P4 +348.
- **Board pass:** tdeck 52/1/0, guition_s3 55/1/0, p4 68/1/0, guition_p4 60/1/1 (`test_the_pointer_is_the_gsl3680`). Those totals come from the first run, where each board's only extra failure was the kstop guard, plus that guard's rerun after the cycle-2 baseline (4/4 pass). The four new checks per suite passed on the first run.
- **Boot, `board.py reboot`→state, same session, this vs dev:** T-Deck 4.81 / 4.74 s (Python starts 47 ms later, the logo's cost) · Guition S3 5.27 / 5.27 · P4 9.30 / 10.35 · Guition P4 18.28 / 18.61.
- **S3 `--uncap` roster, this vs dev:** within 0.4 fps on every cart. The largest moves are Guition S3 Coin Quest 67.1 / 68.5 and Brick Siege 53.2 / 52.3. Bench µs/op is within 5%. T-Deck `line` reads 125 in both medians; the diff's 62.5 is one quantised sample.
- **Zero:** 396,256 B headroom; flashed and serving `/carts.json`.
- **Not done:** the FPS chip and frame-time HUD in C, the C diag ring (`moy_diag.c`; the T-Deck rings the kernel's HITCH/LOOP from Python), `vol` (it writes the console's settings row), the §7 board glue.

### nikola-j — 2026-10-08

**Sprint 4, step 1 — first landings (worktree `cartpath`, not on dev).** Three commits (b3c69da9, 34c0d134 after the §9 one), with `make test`, `tools/preflight.sh --web` and the four-board pass green.

- §9 rewritten as the owner's decisions of 2026-10-08.
- Meters: a fifth upcall class REFUSED; `state` carries `upcalls` (last frame) and `upcall_totals` by class. moycore's trampolines count APP, a wasm session's VM-task requests count SERVICE. `native/moy_play/upcall_sites.txt` + `tests/test_upcall_sites.py` hold every `mp_call_*` site in the run path's trees.
- `moy_play_vm_free` in C and `tools/vm_free_census.py`: 4 of 31 seeds VM-free (the four Lua seeds), every PICO-8 import manifest and every compiled-cart manifest VM-free.
- `runtime/tick_model.py` → `native/moy_play/moy_tick.c` (float on every tier; a double build matched the Python model frame for frame over 600 fuzzed runs before the Python was deleted). A tick trace joins the survival set.
- `native/moy_store/moy_img.c`: the moyimg decoder in C, held to `moyimg.py` over every shipped image and the corrupt forms.
- `native/moycore/moycore_run.c`: moycore's console half with no VM in it, shared by the boards' binding and both host shims; the config crosses as a C table, so a compiled cart's config reads no longer cross to the VM task.

Four-board pass (this tree): tdeck 52/1/0, guition_s3 55/1/0, p4 68/1/0, guition_p4 60/1/1 (`test_the_pointer_is_the_gsl3680`) — dev's.
Per-frame meter, VM up: a quiet launcher frame 3/0/0/0/0. Under Bullet Storm on the Guition S3, 3/3/0/0/0 (three trampolines a frame); under Sakura Lua on the T-Deck, APP only now and then. Those are what the rest of step 1 takes to zero.
HEAPCAPS at the launcher, this image: T-Deck psram free 6300880 / largest 5767168, sram 74159 / 23552; Guition S3 psram 5863952 / 5505024, sram 48995 / 31744. Not yet compared against dev in the same session: the gate's meters are step 4's.

The Zero rebuilt and reflashed (its loop changed): 396,448 B headroom, serving `carts.json`.

Not yet: the scene and actor rows, the IMAGE handle, `moy_play.c` with the runtime map's three rows, the wasm session's requests through the kernel's volume (the store still borrows the VM's mount table on a board), then steps 2–5.

### nikola-j — 2026-10-08

Sprint 4 step 1, worktree branch `cartpath2` (not on dev): c8c88991, b896cc2f, 502be7fd.

**The Lua half of checkpoint 1 holds on all four consoles.** `col`, `mouse` and `draw_layer` are C (draw_layer over the layer restore moved into moy_gfx's kernels, so the GDMA predicted copy survives), and `state` carries each run's VM-free verdict (`run`). Bullet Storm and Sakura Lua read `lua/free` and **0 APP, 0 SERVICE, 0 REFUSED** a frame (was 3 APP on Bullet Storm), new on-glass test on every console.

Four-board pass (same session): tdeck 54/1/0, guition_s3 57/1/0 (rerun alone after the component-cache lock race), p4 70/1/0, guition_p4 62/1/1 (`test_the_pointer_is_the_gsl3680`, known). Each +2 = the new zero-crossing test.

Uncapped, diag off, wifi off, branch vs dev 34c0d134, same session (fps drawn, median):

| cart | Guition S3 dev → branch | T-Deck dev → branch |
|---|---|---|
| Bullet Storm | 55.0 → 57.1 | 61.2 → 61.2 |
| Sakura Lua | 63.9 → 65.3 | 61.4 → 61.1 |
| Brick Siege Lua (linked) | 56.0 → 56.4 | 57.8 → 57.1 |
| Sky Run | 63.0 → 63.4 | 61.0 → 61.0 |
| Star Catcher | 62.5 → 62.5 | 61.2 → 61.2 |
| Brick Siege (linked) | 45.1 → 45.2 | 55.4 → 56.6 |

Bench µs/op flat on both (spr 21.0/15.5, rect 29.4/23.1, print 55.0/50.0 branch; dev 21.0/15.5, 28.8/23.1, 53.8/50.0); Bench Lua layer phase 55.5 fps (S3) / 62.5 (T-Deck), as dev.

Launcher heapcaps on the branch: T-Deck psram free 6,637,556 largest 6,553,600, sram free 134,231 largest 94,208; Guition S3 psram 5,990,456 / 5,898,240, sram 96,627 / 55,296 (not A/B'd against dev). Zero: 394,496 B headroom (was 396,448; flashed, `carts.json?pin=9804` serving). Not measured this session: P4 desk/drag medians, KERNEL_SRAM, boot time.

Still open in step 1: moy_play.c's launch/frame/end/info and the runtime rows, the scene/actor and image rows (APP at load, not a frame), and a compiled cart's file requests through the kernel's volume (SERVICE per read).

### nikola-j — 2026-10-08

Sprint 4 step 1, worktree branch `cartpath3` (not on dev): 68e673e6, ed0ebc51, ed8df237, ec6ae882, 90eed540, 51a7d2d6.

- **moycore's Lua half has no VM in it** (`native/moycore/moycore_lua.c`). It holds the allocator, the pool, open/load/frame/close and the p8 helpers. The profilers reach it through a const hook table in the binding.
- **The Player drives the frame in C** (`native/moy_play/moy_play.c`).
  - `launch`/`bind`/`open`/`frame`/`end`/`info`. The map's rows carry ops: lua and wasm call `moycore_frame`; python has `vm` set and no ops.
  - The snapshot is filled from the input table. The queued audio plays straight into the session; `AudioBank.touch()` pushes the bank to the open sessions.
  - `state.play` reports the run's books and the stack high-water mark.
- **`moy_files.c`**: `cart_files.py` in C, held to it by a parity suite. It is built into the images but not yet called.
- **On glass**, on all four consoles: Bullet Storm, Sakura Lua and the Blit Wasm fixture read 0 APP/SERVICE/REFUSED, both per frame and in the run's books since launch.
- **Pass** (ec6ae882): tdeck 54/1/0 · guition_s3 57/1/0 · p4 69/1/1 · guition_p4 62/1/1 (`test_the_pointer_is_the_gsl3680`).
  - The p4 failure was `test_twenty_soft_resets_leave_psram_flat`: PSRAM drifted 68 B at cycle 14, over a 64 B limit. It passed on rerun.
  - The new compiled-frame check: 3/3 on each board.
  - `make test` 6120 passed; `preflight.sh --web` green.
- **Uncapped, this/dev 502be7fd, same session (fps):**

  | cart | Guition S3 | T-Deck |
  |---|---|---|
  | Sky Run | 62.9/63.0 | 61.2/61.0 |
  | Hop Quest | 60.6/60.9 | 60.8/60.9 |
  | Star Catcher | 62.5/62.5 | 61.2/61.2 |
  | Brick Siege (linked) | 45.2/45.8 | 57.1/56.4 |
  | Brick Siege Lua (linked) | 55.6/54.6 | 59.3/59.0 |
  | Sakura Lua | 65.7/65.1 | 61.1/61.2 |
  | Bullet Storm | 57.0/56.6 | 61.1/61.2 |
  | Coin Quest | 67.5/68.3 | 61.1/61.1 |
  | Jet Teapot | 21.6/21.5 | 21.7/21.4 |

- **Bench µs/op:** within noise on all four consoles. The P4's `sspr` is bimodal (62.5/122.5). Phase p50 is equal within 1 ms.
- **#58 desk/drag medians (ms), this/dev:**
  - P4: picker 32/32 · settings 15/15 · window 45/45 · app 9/9 · library 35/35
  - Guition P4: 59/59 · 21/21 · 79/79 · 15/15 · 78/79
- **KERNEL_SRAM:** the internal heap total vs dev, fresh boots, is −8 B on the S3s and −16 B on the P4s. The T-Deck's largest block is 94,208 again; the first cut's 20 B of hook statics had pushed it to 90,112.
- **Boot, `board.py reboot`→state, this/dev (s):** T-Deck 5.35–5.62/5.34–5.39 · GS3 5.33–5.35/5.29 · P4 10.40/10.41 · GP4 18.64/18.52.
- **VM task stack high-water mark (bytes free), before the open / after the open / after frames:**
  - Guition S3: 5,452 throughout, for Bullet Storm, Sakura Lua, Bench Lua and Jet Teapot.
  - T-Deck: 6,232 throughout.
  - The cart path sets no new low.
- **Image headroom:** I rebuilt cafae3a2's T-Deck here and got 1,179,840 B (1152 KB, not 1187). dev is 1,138,128 B, so dev is 41.7 KB smaller.
  - By the link map, `.flash.text` grew 83 KB: net/OTA/webhost +35, loop/kernel +23, input with the BLE bond store +23, audio +5, store +5, sprint 4 +4.6.
  - The frozen Python shrank 58 KB, and qstrs grew 3.7 KB.
  - No module is in an image twice: every crossed `.py` left the frozen set, and the uncalled `moy_img.c` is dropped at link.
  - This branch costs a further 3–8 KB per console.
- **Zero:** 391,712 B headroom, down from 394,496. The whole delta is the baked browser console (+2,792 B). Flashed; `carts.json?pin=9804` is serving.

Left in step 1:
- A compiled cart's file requests still cross per read (SERVICE). Wiring `moy_files`/the reads needs the store gate in C, because the T-Deck's card shares the panel's bus.
- The scene, actor and image rows.
- A C launch: today the Python glue opens the runtime before `launch`, so load-time crossings fall outside the books.

### nikola-j — 2026-10-08

Sprint 4, step 1 continued (worktree branch cartpath4, not on dev, not pushed): two commits.

- 67994994: a compiled cart's file requests are C. read_on_vm, wasm_read_now and files_on_vm are gone. The cart's reads and its written files run moy_files' C on the VM task through moy_wasm_on_vm, with no SERVICE crossing. On the T-Deck the card op takes the store's bus gate, which is moy_lcd's sd_guard registered through moy_vol_set_gate. The browser's OPFS keeper drains a C log.
- ac7f32f9: a Lua cart's layers and paint images are the run's own in C on the boards: __layer_new, __layer_spr_img and __image_handle, with images decoded by moy_img.

Gates on ac7f32f9:
- make test: 6121 passed.
- preflight --web: green.
- Four-board pass: tdeck 56/1/0, guition_s3 59/1/0, p4 72/1/0, guition_p4 64/1/1 (the known gsl3680 failure).
- The on-glass crossing check now reads SERVICE and REFUSED totals from before the launch, and runs Hello Wasm (which reads its greeting at _init) beside Blit Wasm.
- Zero: 387,440 B headroom; it is flashed and serving carts.json.

Not yet measured this session: the --uncap roster and Bench against dev.

Still to do: the scene/actor rows and a C draw_scene, launch before the load, the host's move onto moy_play, then checkpoint 1.

### nikola-j — 2026-10-09

Sprint 4 step 1 is complete on branch `cartpath5` (2a70dd33, not on dev): scenes and actors in C (`native/moycore/moycore_scene.h`), the run launched before its load, a Lua run's images as IMAGE rows and its pixels as BUF loans to the run's OWNER row, and the host running the boards' glue and Player (`runtime/moycore.py`, `runtime/moyhost_lua.c` over `moycore_lua.c` and `moy_play.c`, with the compiled-cart shim in the same library). `lua_host.py` is deleted.

Gate: make test green, preflight --web green, board pass tdeck 56/1/0 and p4 72/1/0.

Checkpoint 1 on the T-Deck:
- The census agrees with `state`'s verdict for every cart that runs.
- From launch to exit, Bench Lua, Bullet Storm and Sakura Lua make 0 APP, 0 SERVICE and 0 REFUSED crossings.
- Brick Siege Lua makes 1 SERVICE crossing per frame (406 in 406 frames). That is its multiplayer link service, which is step 2's `moy_match.c`.

Uncapped roster, dev vs step 1, same session (fps):

| cart | dev | step 1 |
|---|---|---|
| Brick Siege | 60.6 | 60.1 |
| Brick Siege Lua | 60.7 | 60.7 |
| Sakura | 61.2 | 61.1 |
| Sakura Lua | 61.2 | 61.1 |
| Hop Quest | 61.0 | 61.0 |
| Sky Run | 61.1 | 61.0 |
| Letter Blitz | 58.8 | 54.8, then 58.9 and 58.0 on remeasure |
| Star Catcher | 61.2 | 61.3 |

Bench on the T-Deck: per-verb µs/op is within one step. Every phase's fps is equal except logic (43.4 on dev, 45.4 on step 1). The ray phase's p50 is the same; its tail differs (worst 106 ms against 76 ms).

### nikola-j — 2026-10-09

Sprint 4 step 2 (the cart path) landed on branch `step2` as `2be6aeb2`, not yet on dev. It covers the chrome in C (`moy_chrome.c`), netplay in C (`moy_match.c`; `netplay.py`, `moy_espnow.py`, `system_menu_ui.py` and `MOY_SVC_LINK` deleted), `state`/`run`/`end` as kernel words, the crash record's GAME role, and the kernel run as the loop's foreground.

**Checkpoint 2** (T-Deck and Waveshare P4, VM up):
- The four VM-free seeds (Bullet Storm, Sakura Lua, Brick Siege Lua, Bench Lua) make zero upcalls of every class from launch to exit, on both boards.
- Brick Siege Lua's SERVICE crossing per frame is gone. Dev makes `[3,0,0,1,0]` upcalls a frame in a match; this branch makes `[0,0,0,0,0]`.
- T-Deck census: every VM-free seed agrees, and all four run.
- Ctrl-C ends a run in front with why SERIAL and reaches the REPL. The next VM runs the cart again.

**Linked match** (T-Deck + P4, Brick Siege Lua, same desk, back to back):

| | ticks/s | stalled ticks, T-Deck | stalled ticks, P4 | upcalls |
|---|---|---|---|---|
| this branch, both boards in front, 86 s | 27.0 | 10.1% | 9.2% | 0 |
| dev, console path, 62 s | 26.5 | 8.1% | 18.0% | — |

Both settled at delay 2. Neither reaches #65's 2%/29.5 on this desk today, but the branch holds against dev.

**Gate:** make test 6139 passed; preflight --web green; board pass tdeck 63/1/0, p4 79/1/0.

Fixed during the step:
- An unpaced game in front never ticked.
- The front flooded the radio with broadcasts (17 ticks/s, 47% stalled). Sends now wait 16 ms between retries and resends.
- The interrupt character was off for the loop's whole life, so Ctrl-C never reached the REPL on dev.
- A soft reset left moycore's run open.

The Guition boards and the browser were not run (owner's scope for this step).

### nikola-j — 2026-10-09

Sprint 4 step 3 (the VM stop) is committed on worktree branch step3 as a93bcd27. It is not on dev yet.

**T-Deck, checkpoint 3:**
- `kstop 100 stop` stayed flat to the byte. With the VM down, PSRAM read 7,930,712 free and 6,553,600 largest on every cycle, and `route=kstop lease=dev` read back on each one.
- Doom ran with the VM down (`vmstop force`, because Doom fits a fresh T-Deck). `state` showed `vm:false`, `run.stop:"stops"`, `vm_down:true` and play upcalls [0,0,0,0,0]. It ran at about 52 fps.
- 20 Doom launch/exit cycles: PSRAM after the stop and before the load was 7,930,724–7,938,744 free. The largest block held flat at 6,553,600 from the second cycle on.
- On the same boot, the `kstop stop` no-cart baseline was 7,930,720 / 6,553,600, so the gap is within 64 KiB. Both are above §6.1's 4 MiB / 3 MiB.
- A Ctrl-C during a stopped run gets back to a VM.
- Every seed Lua run reads stop `fits` and keeps the VM.

**Board pass:** tdeck 66/1/0 (three new stop checks), p4 79/1/0.

**Not done yet:**
- The Guition S3 has no `MOY_VM_STOP` lever. Its stop and its card remount have not been run on glass.
- The largest block at the down point is 6.5 MB, against 7.6 MB before any launch on that boot: something allocated at the first launch splits it.

Step 4 (the return, measured) is next.

### nikola-j — 2026-10-10

## Sprint 4 step 4 (step4 5b737e41, not pushed): the launcher levers and the gate's numbers (T-Deck)

All raw. The T-Deck runs the step-4 image unless marked. Bytes unless marked. Doom's footprint at the fit check is **need 2905822 total / 1814176 block** throughout.

### 1. The two launcher levers, and the start measured by its parts

`state` now carries `start`: the kernel stamps each VM start (`moy_kernel.stamps()`). The parts are: vm (the last VM's end to the next `mp_init`), imports (to `build_desktop`), workstation (the store's scan included), wiring, and first_frame (`boot_ok`). All in ms.

What landed:
- **The editors.** The block, map, scene and music editor UIs and the paint surface are built at their first use. The shell imports `editors_base`, `editors_code` and `editors_sheet` directly, so a start no longer loads the `editors` umbrella, `editors_paint_map`, `_block`, `_music`, `_scene` or the four `*_editor_ui`/`paint_layer` modules.
  - Measured on glass: re-importing that set costs about 110 ms and 36 KB of GC heap.
  - Their constructors cost about 8 ms and 4 KB in all.
- **The apps.** I measured each app's construction on glass:
  - artwork (Paint): 278 ms and 175 KB. Its `PaintDocument` and the 19,200-iteration Python loop that builds its thumbnail.
  - appearance: 2.0 ms. storybook: 2.1 ms. files: 2.7 ms. calc: 2.0 ms. getcarts: 2.5 ms.

  So the lever is **Paint's document, built at its first use**, and the blank thumbnail is now filled with no per-pixel walk. The registry stays eager, because the identity, relayout and window wiring read the live app objects.

**Boot, census armed (`lite`), 2 boots each:**

| | total | vm | imports | workstation | wiring | first frame |
|---|---|---|---|---|---|---|
| before (dev + stamps) | 4253, 4255 | 435 | 994 | 1629, 1631 | 1035 | 160 |
| after | 3981, 3981 | 435 | 902 | 1422 | 1066 | 156 |

- Before, armed: the top-level `desktop_spine` import was 912 ms inclusive (`console` 825). The shelf scan is about 1050 ms inside "workstation".
- Unarmed, before: one sample, stamps (0, 435, 1313, 2889, 3724, 4087), so total 4087.
- Unarmed, after: 10 boots, totals 3805 3831 3839 3850 3862 3874 3698 3711 3732 3754. Parts: vm 435, imports 916–922, workstation 1280–1461, wiring 901–906, first frame 156–160.

**Return start after a stopped Doom run:**
- Before (census armed): 3784 (vm 173, imports 1046, workstation 1376, wiring 1048, frame 141) and 3760 (149, 1047, 1377, 1047, 140).
- After, unarmed, fresh boots: 3640 3638 3637 3643 3637. Parts: vm 145–150, imports 1128–1131, workstation 1171–1175, wiring 1046–1049, frame 141–143.
- After, unarmed, after the session: 3677 3679 3683 3680 3688. Parts: vm 144–149, imports 1160–1162, workstation 1169–1177, wiring 1056–1059, frame 142–143.
- A `kstop 1 stop` return (no cart): fresh 3369 3384 3385 3387 3384; after the session 3659 3663 3663 3667 3667.
- **The before and after return figures are not like for like** (armed against unarmed). With the census armed, the step-4 image's return start **overflows `mp_task`'s stack during its imports**. That is a stack-overflow panic and a reboot, every time (2/2). The census's `__import__` hook nests Python frames per import level: an armed fresh boot leaves **88 bytes** of the task's stack never used. Unarmed returns are clean, with 5272 bytes left after a stopped run and its return. The armed census cannot measure a return any more.
- Seen in the stamps: imports are about 210 ms slower at a return than at a boot (1130 against 920), on the same image.

Inside wiring, measured live: `load_icon_sheet` 281 ms, `load_system` 151, `carts.slim` 116, achievements 4.

**Exit to launcher, normal exit with the VM up** (`tools/mem_census.py tdeck launcher`, Star Catcher, 3 exits):
- `ws.exit()` call: 122, 123, 123 ms.
- Launcher frame seen by: 312, 257, 261 ms (host-polled).

### 2. Doom after the scripted session (the acceptance test, §1.1)

`tools/mem_census.py`'s session ran in 82 s, every step, on each of 5 boots. After it, **`need` did not stop the VM on any boot: Doom fits with the VM up**. It loaded and ran with the VM up at about 45.3 fps (136 frames in 3 s) on all 5.

Fit check with the VM up (free / largest, the verdict's own reading via `info()[13]`):

| | worst of 5 | §6.1 floor |
|---|---|---|
| fresh | 6687456 / 6684672 | 4194304 / 3145728 |
| after the session | 5261132 / 4849664 (the VM's heap is 2095852 there) | 4194304 / 3145728 |

- Fresh, all 5 boots: verdict `fits`, Doom ran with the VM up at about 46.0 fps.
- Before the step-4 launch reorder, the fresh fit read 6650864 / 6553600. The Python Player built its audio session and namespace before the launch.

### 3. Cart-available PSRAM with the VM stopped (`vmstop force`), worst of 5 boots

| | STOP down (free / largest) | `kstop 1 stop` down, same boot |
|---|---|---|
| fresh | 7921204 / 6553600 | 7930716 / 6553600 |
| after the session | 7878688 / 6160384 | 7726692 / 6160384 |

- The fit check at those runs' verdicts (VM up): fresh 6694588 / 6553600; after the session 6652088 / 6160384.
- In every round both stops follow a VM-up Doom run on the same boot. Within 64 KiB of the no-cart baseline: largest equal every time; free within 9.5 KB fresh, and 152 KB *above* it after the session.
- **The first stop on a fresh boot with no compiled run before it** (heap walks, 4 boots): 7983388 / 7602176 twice. The other two boots read 7975632 / 6684672 and 7983388 / 6684672.
- **The second and third stops of a boot:** 7973988 / 7602176. That equals the `kstop` baseline (7983844 / 7602176).
- For comparison, dev a93bcd27: Doom down 7938756 / 6553600, `kstop` down 7984744 / 7602176.

### 4. The largest-block split, explained

`heapwalk` (dev word) lists PSRAM's blocks by address. `heapwalk stop all` walks at a stop's down point and at its run's end.

Three causes were found, and each is fixed:
1. **The Python Player built its world before the launch.** Its audio session (a 33792-byte `moy_audio`) and namespace were made with the VM up, inside the free run the stop then widens. The Player now launches, and decides the stop, before building anything.
2. **The Player's run row and the resume record were made at the first launch.** They are made before the VM's first area now (`moy_kernel_reserve`).
3. **The stopped run's front chrome list (3648 B) and the stream ring (4096 B) were made during the first stopped run.** Both are reserved there too.

Two things remain:
- **After any VM-up compiled run on a boot** (a fitting Doom), every later stop's largest block is 6553600 (fresh) or 6160384 (after the session). The `kstop` baseline on that boot reads the same. Not found yet.
- **About 50 bytes alive from the launch to the run's end**, on 2 of 4 fresh boots, leave the first stop at 6684672. Owner not identified.

### 5. The link lease

A run that held `link` left it held after a return start: the run's Player teardown never ran. The return start now runs the radio half of that teardown (`Player.release_radio`). On glass, the forced-stop run held `link` at launch and `wifi_held` read `[]` after the return, 10 of 10. The T-Deck suite's Doom test now holds it.

### 6. Zero upcalls, launch to exit

`tools/vm_free_census.py --board tdeck` is the new glass census tool; its judgement is pinned in `tests/test_vm_free_census.py`. It covered 19 shelf carts:
- Every verdict agrees with the host census.
- Every VM-free seed game makes no crossing of any class, each as the kernel's front: Bench Lua, Brick Siege Lua, Bullet Storm and Sakura Lua, all `[0, 0, 0, 0, 0]`.

Doom:
- **With the VM stopped:** `[0, 0, 0, 0, 0]` on 10 of 10 runs.
- **With the VM up** (the `need` runs): CONSOLE about 2400, APP 0, DRIVER 0, SERVICE **1** on each fresh boot and 0 after the session, REFUSED 0. A compiled cart is the front only with the VM down, so with the VM up the console's frame drives it. The one SERVICE crossing on fresh boots is not explained. It could be the one-shot OTA-healthy service tick landing inside an early run; that is not verified.

### Gate

- `make test JOBS=8`: 6146 passed, 352 skipped, 1 xfailed.
- `check_docs`: clean.
- `tools/preflight.sh --web`: green.
- `tools/board.py pass tdeck p4` (build and flash), first run:
  - tdeck 64/1/2, p4 77/1/2. Both failures were `test_a_compiled_frame_makes_no_crossing[blit|hello]`: the check compared the run's verdict dict exactly, and it now carries `fit`. Fixed in `tests/on_glass.py`.
  - Those tests rerun: 2/0/0 on each board.
  - Both suites rerun on the same images (`--no-flash`): tdeck 65/1/1, p4 79/1/0.
  - The one T-Deck failure, `test_the_wasm_engine_costs_the_idle_desk_at_most_a_constant`, needs a fresh boot and had none. On a fresh boot it passes 1/0/0.

### nikola-j — 2026-10-10

## Sprint 4 step 5 and the sprint-end gates (branch s4end: d5f0f775, a550acf7, dce3467f; not pushed)

All figures raw. Bytes unless marked. PSRAM is written free / largest. Doom's footprint at the fit check is **need 2905822 total / 1814176 block** throughout.

### A. Step 5 (d5f0f775)

**The runaway watch (#212's rider).**
- Each tick has a budget: 120 pacing slots, clamped to 4–10 s. A watcher on another task ends a tick that overruns it: an esp_timer on a board, a thread on the host.
- A Lua tick is ended by a count hook set from C. It raises on the line it is on.
- A compiled cart's session is terminated, and the cart stops at its next import call.
- On glass, budget 1.5 s:

| board | Lua fixture, VM up | compiled fixture, VM up | compiled fixture, VM stopped |
|---|---|---|---|
| T-Deck | `cart:8: stuck: one frame ran over 2 s…` | `stuck: one frame ran over 2 s…` | `PLAY stuck: wasm_stuck: stuck: …`; Ctrl-C reaches a VM; `info` stuck=True, vm_down=True |
| Waveshare P4 | ended | ended | — (no stop) |
| Guition S3 | `cart:8: …` | ended | ended, the same line |
| Guition P4 | in the suite | in the suite | — |

- **A compiled loop that calls no import** (T-Deck, VM up) was not ended by the watch, as designed. The task watchdog reset the board at about 15 s. The crash record read `kind task_wdt, role game, id wasm_spin, task moy_wasm, what "console hung: no frame in 15s", reset task_wdt`.
- A Python cart's tick is not watched; that stays on #212.

**#143.** The error, fit, newer-console and stopped-run panels take their words from one C table, `moy_chrome`'s SAY, under `docs/os_voice_v1.md`. Titles carry the line when there is one: "Your game stopped on line N.", "Your game got stuck on line N.". The fit notice ends with "Restarting the console might free enough.", and the newer-console notice with "Update this console in Settings, then try again." The crash panel is peach on purple, not red.

**#192** is closed against `docs/kernel_cartpath_2026-10.md`. Its two headline figures were taken again on the C path. Celeste Classic, 60 s, PERF DIAG on, WiFi off, capped at 30:

| board | fps median / worst | collections in 60 s | upcalls of the run |
|---|---|---|---|
| Waveshare P4 | 30.0 / 29 | 0 | CONSOLE only |
| T-Deck | 30.0 / 28 | 0 | CONSOLE only |

Gate: make test 6152 passed; check_docs clean; preflight --web green; board pass tdeck 69/1/0, p4 81/1/0.

### B. Sprint-end fixes (a550acf7)

**Stack overflow with the census armed.** The import hook is C now (`moy_kernel.time_imports`), one C frame per level. T-Deck, VM task stack never used (`moy_play.stack()`):

| | armed | unarmed |
|---|---|---|
| fresh boot | 2860 (was 88) | 5276 |
| return start after a forced-stop Doom | 2860, no panic (was a stack-overflow panic) | 5276 |
| after 3 more `kstop 1 stop` returns | 2860 | — |

An armed boot records 141 import rows, eight levels deep. The unarmed margin is unchanged, so the stack size is unchanged.

**The largest-block splitters.** Found with `heapwalk`, a temporary allocation trace with callers and addr2line, and block content dumps.

1. **After a VM-up compiled run:**
   - The Project's audio session, `moy_audio` 33792 plus its bank, stayed open past the VM. A VM's sessions are now closed when the VM ends (`moy_aud_close_vm`).
   - Small kernel blocks were made with the VM up, just above its areas:
     - the store's publish marker (`set_mark`) and a volume's working directory (`moy_vol_enter`);
     - the mixer's session and clip tables;
     - a glass table chunk (224);
     - the decoded OTA key (256, made at the first signature check);
     - a loop table (232, zeros).

     These now come from a 64 KiB kernel pool made before the VM's first area. Its high water after the measurements was 21124, with 0 misses.
2. **The ~50 B block from launch to run end** was the store's publish marker. The launch's recents publish made it, and the run end's pmem publish replaced it.

T-Deck after the fixes:

| | before | after |
|---|---|---|
| fresh boot, first forced stop, down / ended | 6684672 or 7602176 (boot-dependent) | 7912656 / 7602176 at both, 3/3 boots |
| a `kstop 1 stop` after a VM-up Doom, same boot | 7934648 / 6553600 | 7912404 / 6553600 |

The free figure is 64 KiB lower because the pool is held. The residual cut after a VM-up Doom is the I2S driver's DMA pointer arrays: 24 B and 32 B, which IDF allocates with MALLOC_CAP_DEFAULT when the audio output starts at its first focus. A `moy_audio.start()` alone reproduces it. Moving them means starting the output at boot (declined in `docs/kernel_survival_2026-10.md`) or `CONFIG_I2S_ISR_IRAM_SAFE`. The Guition S3 takes no audio.

**Doom's one SERVICE crossing on fresh boots is the OTA-healthy confirm** (moy_loop's once bit, 120 loops after first light). T-Deck:
- Doom right after boot: `[722,0,0,1,0]` on 2 of 2 boots, with `ws.updater.confirmed` False before the run and True after it.
- Doom 20 s later: `[722,0,0,0,0]`.

`upcall_sites.txt` records it.

Gate: make test 6152 passed; check_docs clean; preflight --web green; board pass tdeck 69/1/0, p4 81/1/0.

### C. The gates on all boards (dce3467f)

**Guition S3, `MOY_VM_STOP` on.**
- `kstop 5 stop` in the suite: pass.
- **`kstop 100 stop` with a card read after each cycle** (a listing of `/sd/moybyte/carts` and a manifest read back): 100/100 ok. Every return reported start `return` and `carts_root` `/sd/moybyte/carts`. PSRAM down 7522036–7522048 / 5767168 on every cycle; card reads 13073 → 36321.
- The card handover: the return start takes the open volume (`moy_store.card` at a RETURN start) with no remount, and the card answered on all 100 returns.
- **20 forced-stop Doom cycles from a fresh boot:** 7605224 / 7208960 on all 20, flat from the first.
- A Ctrl-C during a stopped run, Doom with the VM down, a stuck compiled cart with the VM down: pass.
- Doom's frames match the host's 6/6 at 36–57 drawn fps (median 46), VM up, with fit free 5955544 / 4325376.
- Found and fixed on the way: the stop's PSRAM line, a printf right after the teardown, was lost on this board's USB serial on fresh boots. It now goes through the kernel's serial path.

**Guition S3 fit check, worst of 5 boots** (each round: `need` Doom, then `kstop 1 stop`, then a forced stop holding the link lease, on one boot):

| | Doom under `need` | fit with the VM up (free / largest; VM heap) | `kstop` down | forced stop, down before load |
|---|---|---|---|---|
| fresh (5/5 identical) | fits, VM up, ~46 fps, upcalls [2443,0,0,0,0] | 5911612 / 5898240; 1048600 | 7605224 / 7208960 | 7595720 / 5898240 |
| after the session (80 s, 0 step errors) | fits, VM up, 44.3–45 fps, [2413–2422,0,0,0,0] | 4401728 / 4325376; 2096564 | 7401212–7401216 / 4325376 | 7553216 / 4325376 |

- §6.1 floor 4194304 / 3145728: every figure is at or above it, VM up and stopped.
- `need` does not stop the VM for Doom on this board, fresh or after the session: it fits.
- Against the same boot's `kstop` baseline: free is within 9.5 KB fresh and 152 KB above after the session. Largest is equal after the session. Fresh, it is 1.25 MiB lower: that round's forced stop holds the `link` lease, and the radio's buffers placed while the VM is up cut the run. The same stop without the lease reads 7208960, the 20 cycles above.

**Guition P4:** front-run (4 seeds) and Ctrl-C checks added with `front=False`, because its rotated compositor gives no front. 5/5 on glass.

**Browser:** `tools/preflight.sh --web` green, which covers the cart path in the browser:
- `test_web_wasm_e2e` runs the compiled tier, including the newer-console notice through the new C words;
- the web build compiles moy_play with the watch, which is a no-op on the page's single thread;
- the browser suites run in real Chrome.

**The four-board pass** (`board.py pass tdeck guition_s3 p4 guition_p4`):

| board | headroom | result |
|---|---|---|
| tdeck | 1035 KB | lost the build's index.lock race; rerun alone: **70/0/0** (Doom's frame check now runs; its cart is built) |
| guition_s3 | 1072 KB | 69/0/4: the VM-free frame check expected `fits|lever` and now reads `front`. With KEEPS fixed, the suite rerun on the same image gave **72/0/1**; the one was `test_the_wasm_engine_costs_the_idle_desk_at_most_a_constant`, which needs a fresh boot, and on one it passes 1/0/0 |
| p4 | 1820 KB | **82/0/0** |
| guition_p4 | 1795 KB | **74/0/1**, the known `test_the_pointer_is_the_gsl3680` |

**The Zero:**
- Built from the branch: 2781328 of a 3145728-byte slot, **364400 headroom (355 KB)**, above 256 KiB.
- `GET http://moybyte-zero.local/carts.json?pin=9804` answers 200 with 684411 bytes.
- **Not flashed:** this session's standing rule is never to open the Zero, so it serves the image it had.

Gate: make test 6163 passed; check_docs clean; preflight --web green.

### nikola-j — 2026-10-10

Sprint 5 (app ABI), worktree branch `appabi`, not on dev:

- `20ffc111` kernel_appabi rewritten for the owner's answers (no place contract, grants by `id`, user files to C, C spine everywhere, clipboard 4 KiB C row, persist out, cart-shaped compiled apps); the pass order is now ten steps.
- `47e267d6` step 1, the table and the nets: `native/moy_app/roles.json` (115 rows, 13 roles, all Python-served today), `tests/test_roles.py`, the roles trace on CPython and on the T-Deck desktop (board object model), per-frame budgets per verb. Measured per drawn frame: Paint theme.colors 25 and glyph 13; Appearance theme.colors 9, wallpaper.carts 1, wallpaper.preview 1; Storybook carts.all 1; Files theme.colors 6; every app surface.canvas 1.
- Gate: make test 6169 passed / 375 skipped / 0 failed; check_docs clean; preflight --web green; board pass tdeck 69/1/0 (1035 KB headroom), p4 81/1/0 (1820 KB). The one skip on each is the Doom test: the recipe's Doom cart is not built in this checkout (nor in the main one).

### nikola-j — 2026-10-10

Sprint 5 step 2, `86e01e64` (worktree `appabi`): ctx.shell closed (FileGridView takes the files role; Paint declares files), nav.app deleted, persist out of the role verbs, the stop's route refusal named "place" (MOY_PLAY_KEEP_PLACE). New on-glass check on the T-Deck: Doom started as Storybook's PLAY starts it, under vmstop force, keeps the VM with stop=place.
Gate: make test 6180 passed / 365 skipped / 0 failed; check_docs clean; preflight --web green; board pass p4 82/0/0 (1821 KB headroom), tdeck 71/0/0 (1036 KB) — the new check needed a ws.exit() to end a VM-up run (the kernel's `end` answers only a VM-down front), and the rerun after that fix needed a fresh boot for the wasm idle-SRAM guard. Doom is now built in the worktree, so the Doom tests ran.

### nikola-j — 2026-10-10

Sprint 5 step 3, `f925ec0c` (worktree `appabi`): the C spine on every tier. native/moy_spine has no hook; every image, the browser's wasm and the desktop MicroPython link it; the CPython host registers the ctypes binding as moy_spine (runtime/__init__.py). runtime/moy_spine.py is now tests/spine_twin.py, the oracle (test_moy_spine, the random walk, vm_suite's python leg, the traces' interface legs).
Gate: make test 6181 passed / 365 skipped / 0 failed (the first run caught a clobbered comment line in tools/esp32_build_lib.sh, fixed before the rerun); check_docs clean; preflight --web green, browser built and its Chrome suites passing on the native spine; board pass tdeck 71/0/0 (1031 KB headroom), p4 82/0/0 (1817 KB). The Zero now compiles moy_spine; its build and headroom wait for the sprint-end gate.

### nikola-j — 2026-10-10

Sprint 5 step 4 (af9aad38, worktree branch appabi2, not on dev): native/moy_app.

- Grant table of its own (htab kind 12 GRANT) naming an OWNER, keyed by the cart's id; shipped grants idempotent by id, run grants end with the run. KSTOP down line reads `grants=N`; the T-Deck suite holds it flat across `kstop 5 stop`, and the clipboard text across the stops.
- Policy in C (permission map, kinds, manifest refusal, id_for). Prefs/strikes now keyed by id (Notes: `moybyte.notes_*`).
- Settings rows are the kernel's on a board, saved through their own saver (`moy_settings_flush`); prefs writes reach the same path.
- Damage = ALL/AGAIN kernel flags folded at the frame gate's existing fold.
- Clipboard: 4 KiB PSRAM row, `kind()`/`seq()` rows, over-long put answers False and keeps old text.
- Bench role row, T-Deck: role read 2.4 us vs attribute hop 1.8 us (budget hop + 1 us).
- Gate: make test 6184 passed / 376 skipped; check_docs clean; preflight --web green; board pass tdeck 71/0/0, p4 82/0/0 (Doom checks run after building the recipe cart in the worktree).

### nikola-j — 2026-10-10

Sprint 5 step 5 (worktree appabi3, commit 324b7635, not on dev yet): the surface row and the live token table as C rows.

- Each grant carries a surface row (CANVAS handle, size, origin, scales, window flag, bar_h). The console writes it at every change: relayout, a layout-context install with the window's origin, a viewport draw, canvas promote and degrade, the app canvas, a new grant. The pointer is the console's `moy_input_ptr_t`, bound live and let go at the VM's end. The live token table (a 28-role vocabulary) is written by the look under a generation; `theme.colors()` is a dict rebuilt only when the generation moves.
- `surface.glyph` and `theme.set*` stay Python-served through registered servers and are counted in `app.served()`. A user app's `bar_h()` is now the row.
- Nets: parity oracle extended; the roles trace drives every new row; a live-shell check fails any surface or theme read that disagrees with the shell (fullscreen and desk); a two-window desk golden whose hashes are unchanged from before the change and which goes red with the install write removed.
- Gate: make test 6188 passed / 0 failed; check_docs clean; preflight --web green; board pass: tdeck 71/0/0, headroom 1013 KB; p4 82/0/0, headroom 1795 KB (Doom built).
- Role reads in µs per read, loop and call included:

| board | clipboard.seq() | theme.colors() | attribute hop |
|---|---|---|---|
| T-Deck | 3.56 | 3.59 | 3.00 |
| P4 | 2.27 | 2.33 | 2.16 |

Both are within the hop + 1 µs gate.

### nikola-j — 2026-10-10

**Sprint 5 step 6: the shell servers for Python callers** (worktree branch `appabi4`, commit d61460d5, not landed)

What landed:
- Every role object is native/moy_app's now. `files`, `carts`, `nav`, `notify`, `wallpaper` and `install` are role types whose rows are all served in Python (`SERVED` rows in `modmoy_app.c`, generated classes in the ctypes binding): the grant is checked (`moy_app_holds`), the call counted in `app.served()`, and the server the console registered (`runtime/shell_servers.py`, `serve_all`) called with the grant first. `surface.glyph` and `theme.set*` moved onto the same path and are `shell` rows; the table has no `python` server left.
- `artwork` is two C rows, `current` and `follow`, over Paint's settings rows `paint_doc_kind`/`paint_doc` (JSON strings decoded and written in C, `\uXXXX` and surrogate pairs included). `ArtworkService` is Paint's own model (`PaintAppLayer.service`, `ws.artwork`), built over Paint's grant (`PREFS_NS = "paint"`). The copy verbs moved to `runtime/picture_copies.py`, which Paint and Files each run over their own roles; Files now holds `carts` and `wallpaper`, Appearance drops `artwork` (My Art's card is `wallpaper.thumbnail`, the backdrop's own decode), Storybook reads Paint's picture through `artwork.current` + `files`.
- Sessions: `begin`/`end` on files and carts, bookkeeping only (`StoreHandle.open`); every verb is one store op inside the bus gate; a leaked session ends at the next frame's start and at a run's end (`end_all`). `install.session(fn)` became the Python-only `install.op(fn)`. `_RawFiles`/`_RawCarts`/`batch` are gone; `app_context.py` is `ROLES`, `NO_STORE` and `AppContext` (151 lines from 965).
- New rows: `carts.create`, `carts.journal`, `carts.rescan` (was `apply`), `wallpaper.title` (was `cart_by_id`), `wallpaper.thumbnail`, `install.op`; `nav.play(cart)` returns to the grant's app (`app.grant_id`).

Gate:
- `make test JOBS=8`: exit 0 (6188 passed, 377 skipped); `check_docs` clean; `tools/preflight.sh --web` green.
- `tools/board.py pass tdeck p4`: tdeck 72/0/0 (71 + the new leaked-session check), headroom 1003 KB; p4 82/0/0 with Doom built, headroom 1785 KB.
- The host leak test (`tests/test_app_context.py`) shown red against a session that holds the gate.

Decisions (in the design doc's section 11): carts cross the Python binding as the live list's dicts (the ROLE door names them by folder); the install role's lease and engine rows stay shell (never granted); `wallpaper.load_copy`/`save_copy` cross in step 7 with the store they write.

### nikola-j — 2026-10-10

**Sprint 5 step 7 — the user-files layer in C** (worktree branch `appabi5`, commit 98ecd593, not on dev yet)

- `runtime/moy_files.py` + `runtime/moy_file_ops.py` → `native/moy_store/moy_ufiles.{h,c}` (kinds, vault rule, project kinds, naming, trash, #111 sidecars, provenance, codecs incl. moyimg encode and cover encode/decode) and the wallpaper copy. Python deleted.
- Parity: a seeded 484-verb workload's per-step digests (answers + every store byte) recorded from the Python before deletion; the ctypes host binding and the desktop MicroPython module (both object models) reproduce them byte for byte.
- Power-cut matrix: 3505 → 3997 cuts (save, sidecar append, rename, delete-to-trash on FAT and littlefs).
- Built with `moy_app` (module `moy_ufiles`); the Zero denies it. Every files row and `wallpaper.load_copy/save_copy` are now `c` in roles.json; `FilesServer` deleted. moy_app reaches the layer through a bound verb table.
- Behaviour deltas: grant kind enforced in C; item reads use the recovering read (torn save reads whole); sidecar records canonical (CPython json.dumps form) on every tier.

Gate: `make test` 6194 passed / 0 failed; check_docs clean; `preflight --web` green; board pass tdeck 72/0/0 (headroom 971 KB), p4 82/0/0 (headroom 1745 KB), Doom checks via `--no-flash -k doom` after `build_cart.py`.

### nikola-j — 2026-10-10

**Sprint 5 step 8 — the ROLE upcall** (commit 3bfab1c0 on branch appabi6, not pushed)

- `moy_app_role(a, g, row, arg, n, ans, cap)` is the one door for a compiled app: any roles.json row by index, arguments as length-prefixed fields, int32 back (negatives are moy_app codes). C rows run in C. A files blob the user-files layer allocated is copied out and freed with `moy_app_buf_free`. An answer longer than the buffer answers FULL.
- Shell rows go through `moy_app_door_bind` to `moy_loop_role`. It is counted **ROLE**, the sixth upcall class after REFUSED, so the first five keep their indices. With no VM or no dispatcher it answers NEEDS_VM and is counted REFUSED.
- The Python half is `shell_servers.RoleDoor` (`moy_loop.role`).
- `upcall_sites.txt` has the `vm_role` row. Its test holds every counted class to moy_loop.h.

Gate:
- `make test`: 6201 passed
- `preflight --web`: green
- board pass: T-Deck 72/0/0, P4 82/0/0 (Doom built)

Image headroom: T-Deck **959 KB** (971 at step 7, so −12 KB), P4 1734 KB.

### nikola-j — 2026-10-10

**Sprint 5 step 9: the wasm import adapter** (commit 98318fa7 on branch appabi6; moy-spec 8c5f06b + b14adf8 on its branch vendor-ext-imports; nothing pushed)

- **moy-spec proposal:**
  - SPEC.md §16.2 lets a cart import from the module of a vendor extension it declares.
  - libmoy adds `moy_wasm_check_ext` and `moy_wasm_check_bytes_ext`, which take `(module, name, type)` extension tables.
  - `moy check` reports declared extension imports as a warning (`wasm.extension`).
  - moy-spec preflight: green.
- **Adapter:** `native/moy_app/moy_app_wasm.c` has 24 natives, imported from `moybyte.app` as `<role>_<verb>`. Writes, prefs, files and shell rows hop to the VM task. Theme and clipboard reads run in place under a new seqlock.
- **Grant:** the Player binds the run's grant and role mask. An import outside that mask is refused at load, with the import named.
- **Verdict:** rule 2 admits a wasm app; rule 3 maps each permission through the role table. A shell-served import keeps the VM, and the census line reads `wasm vm import moybyte.app.theme_set_variant`.
- **Bug fixed:** a user app run in the kernel's front never healed its crash guard. It now heals at the end of the run, from the run's own books.

Gate:
- `make test`: 6217 passed
- `preflight --web`: green
- board pass: T-Deck 73/0/0, P4 83/0/0 (Doom built)
- The fixture makes zero crossings except the console's own frame on the host, in Chrome, on the T-Deck and on the P4.
- With one permission removed, it is refused at load, naming `moybyte.app.prefs_get`.

**The hop:** 38 µs per call on the T-Deck, 34 µs on the P4. This excludes the rows' own work: prefs get+set with its flash flush took 112 ms on the T-Deck and 33 ms on the P4.

Image headroom: T-Deck **950 KB** (−9 KB since step 8), P4 1724 KB.

Seen once and not reproduced: in two full P4 suite runs before the crash-guard heal fix, the compiled-frame checks raised "native stack overflow". They passed alone, and the full suite has been green twice since the fix.

### nikola-j — 2026-10-10

**Sprint 5 step 10: sprint end** (commit 1f59cc04 on branch appabi6, not pushed)

`docs/app_api_v1.md` was read in full against the code. Corrections:
- `nav.app` is gone; `nav.open_app` is the only seam.
- Added a pointer from the role table's wasm column to the compiled-app section.
- The crash guard heals a kernel-drawn run when it ends.
- Fixed the Notes example's size and removed a changelog parenthetical.

Board pass on all four consoles (step-9 image, 98318fa7):

| board | passed/skipped/failed | image headroom |
|---|---|---|
| tdeck | 73/0/0 | 950 KB |
| guition_s3 | 73/0/0 | 988 KB |
| p4 | 83/0/0 | 1724 KB |
| guition_p4 | 74/0/1 | 1698 KB |

- guition_p4's one failure is `test_the_pointer_is_the_gsl3680`, the known one.
- guition_s3's first build lost the component manager's `index.lock` race. The rerun was a fresh flash and boot, so the idle-SRAM guard was included.

**The Zero:** the image builds with **313 KB** headroom over its 256 KiB floor. `GET http://moybyte-zero.local/carts.json?pin=9804` answers 200 (684 KB) on the firmware it already runs.
- It was **not flashed**: my standing instructions say never to open the Zero. Flashing it is left for the owner or a session that is allowed to.

**T-Deck headroom trend:** 971 KB (step 7) → 959 (step 8, −12) → 950 (step 9, −9) → 950 (step 10, docs only). This is slower than the 20–40 KB per step of earlier steps. Steps 8 and 9 added the ROLE door, the adapter and the seqlock, all small C.

**The hop:** 38 µs per call on the T-Deck and 34 µs on the P4. Prefs get+set with its flash flush takes 112 ms on the T-Deck and 33 ms on the P4 of the rows' own work. Also posted to #66.

### nikola-j — 2026-10-11

Sprint 6 step 1 (`cb1da3fb` on the `toolkit` worktree branch, not landed): the nets before the crossing.

- Every canvas keeps its CANVAS row's state, palette and op counters in step, gated or not; `gate_counts()` is real on the host (`tests/test_canvas_row.py` reads the row back through the glass's C).
- `native/moy_ui/style.json` and `strings/en.json` written from today's tables and the strings C draws (49 ids), held equal by `tests/test_ui_style_data.py`, with the token-vocabulary ratchet.
- `tests/ui_twin.py` (the oracle) and `tests/test_ui_twin.py`: 11 widget groups x 48 fuzz cases each, and 24 per-widget op budgets.
- Widget matrix: every kind x every state x both skins x 12 theme sets, 24 hashes pinned.
- Hits capacity measured: 16 rects at most in the goldens' frames (the calculator's keypad); configured 32.
- Gate: make test 6250 passed; preflight --web green; board pass tdeck 73/0/0, p4 83/0/0 (Doom included). Headroom at step 1: T-Deck 950 KB, P4 1723 KB.
- A side of the widget A/B is in #66's body ("The toolkit crossing A/B").

### nikola-j — 2026-10-11

Sprint 6 step 2 (`0329da99`, toolkit branch): `native/moy_ui` and the style in C. style.json → committed `moy_ui_tables.c` (`tools/gen_ui_tables.py`, drift test + a style edit built through native_build that moves only what it edits). Five looks in PSRAM; `runtime/ui.py` is the face (state_colors' identity-keyed tuple cache, `use_skin`/`skin_names`/`active_skin`); `runtime/skin.py` and `set_skin`'s callable seam deleted. Bindings: usermod (consoles, browser, desktop MicroPython), ctypes on the host over the glass's library. Zero denies it.

Gate: goldens, matrix, twin fuzz identical; make test 6268 passed; preflight --web green; tdeck 73/0/0, p4 83/0/0. **Image delta (T-Deck): -400 B** (moy_ui's C against skin.py's bytecode); headroom 950 KB. T-Deck repaint A/B: settings 31 ms, files 13 ms (unchanged, #66). mp_task stack high-water 3596 B (unchanged).

### nikola-j — 2026-10-11

Sprint 6 step 3 (`982e4fa7`): the one UI text path, `native/moy_gfx/moy_text.h`. moy_text (source tag TABLE/PY/DATA/LIT, LIT refused) is mg_text_raw's only caller; the print gate, capi print and the text kernel above scale 1 route through it. Bytes-measured; every truncation (fit, both wraps, moy_chrome's capped prints) backs up to a whole codepoint. ui.wrap_words and moy_chrome's panel_lines are one wrap with two modes; `_print_scaled` is one op (was a rect per glyph pixel); `font.draw_scaled` deleted. Pinned: a non-ASCII host frame, a codepoint fuzz, the panel wrap against a transcription of the old loop.

Gate: goldens/matrix/twin unchanged; make test 6277 passed; preflight --web green; tdeck 73/0/0, p4 83/0/0. **Image delta (T-Deck): +2000 B** (headroom 948 KB). T-Deck repaint A/B: settings 31, files 13 ms (unchanged). Stack high-water 3596 B.

### nikola-j — 2026-10-11

Sprint 6 step 4 (`75ba5d1e`): glyphs. The 12x12 vocabulary is `native/moy_ui/style.json`'s; one C raster derives spans at draw time at any scale (no per-scale packs), draws into the canvas row through the ROW sink (a fill per span), and serves the toolkit (`ui.glyph`/`ui.glyph_id`) and moy_chrome's GLYPH op. Deleted: `chrome._GLYPHS`/`_glyph_runs`/`_glyph_pack`/`_blit_glyph`, `moy_chrome_glyph_put`, `chrome_glyph`, the console_notices push, `SurfaceServer` and roles.json's `surface.glyph` (110 rows). Ratchet: `_GLYPHS` named nowhere in runtime/native/device.

Gate: goldens/matrix/twin unchanged; make test 6280 passed; preflight --web green; tdeck 73/0/0, p4 83/0/0. **Image delta (T-Deck): -3760 B** (headroom 952 KB).

### nikola-j — 2026-10-11

Sprint 6 step 5 (`b8fcf05e`): rows, cells and lists in C. `row`, `cell`, `scroll_cues`, `fill_uncovered` and the scrollbar are native/moy_ui primitives through the ROW sink, op for op against the twin; new `ui.label` and `ui.list`. One crossing per widget (an entry counter pins it); an icon image or a caller's glyph_draw splits it into FRAME/CONTENT. Labels fit in bytes at a codepoint.

Gate: goldens/matrix/twin unchanged; make test 6283 passed; preflight --web green; tdeck 73/0/0, p4 83/0/0. **Image delta (T-Deck): +11408 B** (headroom 941 KB). Running total since step 1: +9248 B.

### nikola-j — 2026-10-11

Sprint 6 step 6 (`d84737a8`): buttons and frames in C. button, chip (+ `kind=`, a `toggle` kind added as data), tab ladder + rects, status band, panel, toolbar, focus ring, dialog, text field, the game-canvas family and the rect algebra are native/moy_ui's. The faces now pass the canvas, rect, text and colours raw and the binding converts (handle + batch flush via the canvas's `_ui`, toward-zero coordinates, masked colours): the first build, converting in Python, cost several times the old bodies and Settings repainted 2 ms slower on the T-Deck; the committed one is back at the A side (numbers in #66).

Gate: goldens/matrix/twin unchanged; make test 6284 passed; preflight --web green; tdeck 73/0/0, p4 83/0/0. **Image delta (T-Deck): +12768 B** (headroom 929 KB; sprint so far +22016 B). T-Deck Settings A/B: 31 ms (A 31); stack high-water 3580 B (A 3596).

### nikola-j — 2026-10-11

Sprint 6 step 7 (`1758f4d5`): Hits, ScrollRegion and DragTap's rules in C over caller-owned buffers (an array('i') of rects with ids interned per clear; a 16-byte scroll state; a 12-byte tap state); the kernel holds nothing between calls. The fling is single precision; `tests/test_ui_physics.py` holds the C to the twin under the desktop MicroPython in the boards' float model (40 scripts, integer offsets per tick). Hit capacity 32 (style.json), FULL said once and raised under HITS_DEBUG.

Gate: goldens/matrix/twin unchanged; make test 6286 passed; preflight --web green; tdeck 73/0/0, p4 83/0/0. **Image delta (T-Deck): +6224 B** (headroom 922 KB; sprint so far +28240 B of the 80 KiB budget).

Handing off after this step (context). Steps 8 (strings), 9 (wasm `ui` rows + fixture) and 10 (sprint end) remain.

### nikola-j — 2026-10-11

Sprint 6 step 8 (`59e0e9f5`, worktree branch `toolkit2`, not on dev): the strings C draws as data. moy_chrome's, the recovery screen's and the kernel's literals read the string table, `native/moy_spine/strings/en.json` (50 ids) generated into `moy_str_table.c`. The table lives in the spine because the kernel's floor draws its words on the Zero, which denies moy_ui. A language pack entry whose conversions differ from English's is refused, and that id reads English. moy_chrome's text ops carry their source (TABLE or PY), and the raster draws them through `moy_text`, which refuses LIT. The serial protocol's choice names stay English.

Gates (`tests/test_ui_strings.py`): a pack with mismatched conversions, a pseudo-locale render of every chrome piece and kernel view with no English, a LIT op never rastered, no literal passed to a raster in `native/`, and a PY-site ratchet (moy_chrome 11, modmoy_gfx 2, kernels 1, moy_ui_draw 1).

Gate: goldens/matrix/twin unchanged; make test 6293 passed; preflight --web green; tdeck 73/0/0, p4 83/0/0 (Doom built). **Image delta (T-Deck): +1872 B** (headroom 921 KB; sprint so far +30112 B of 80 KiB). P4 headroom 1691 KB.

### nikola-j — 2026-10-11

Sprint 6 step 9 (`3466ad5d`, branch `toolkit2`, not on dev): the toolkit's rows for a compiled app. roles.json gains the `ui` role, nine C rows imported from moybyte.app: `ui_kind`, `ui_glyph_id`, `ui_button`, `ui_label`, `ui_list`, and the pump's `ui_hits_clear`/`add`/`pump` and `ui_dragtap` over buffers in the app's memory. They are served by `native/moy_ui/moy_ui_wasm.c` and registered by all three adapters. The rows take no grant and need no AppContext object.

The RUN sink lends the run's draw target as a canvas row. The run's libmoy draw state is saved, reset and restored around each row. The run's look rebuilds when the live theme's generation moves, read under the seqlock. The rows do not hop, so the ~35 µs hop does not apply.

Fixture `tests/fixtures/wasm/app_ui.moy`: on the host its widgets match the Python face's pixels, the cart's pal/camera survive the rows, the run makes zero upcalls and the census reads `free`. A scripted drag through the snapshot scrolls the list offset for offset, as the face's DragTap does. In the browser the widget pixels match the host run's. On the T-Deck and the P4 the widget hashes match the host's in the board's look, and a swipe scrolls the list.

Gate: goldens/matrix/twin unchanged; make test 6298 passed; preflight --web green; tdeck 73/0/0 plus the new check passing on a re-run with `--no-flash -k` (the first full run failed it on a theme mismatch in the test, since fixed); p4 84/0/0, Doom built. **Image delta (T-Deck): +3040 B** (headroom 918 KB; sprint so far +33152 B of 80 KiB). P4 headroom 1687 KB.

### nikola-j — 2026-10-11

Sprint 6 step 10 (`9b836e32`, branch `toolkit2`, not on dev): sprint end.

**Board pass** (`tools/board.py pass tdeck guition_s3 p4 guition_p4`, images `3466ad5d`):

| board | passed/skipped/failed | headroom |
|---|---|---|
| tdeck | 74/0/0 | 918 KB |
| guition_s3 | 73/0/0 | 955 KB |
| p4 | 84/0/0 | 1687 KB |
| guition_p4 | 74/0/1 (the known `test_the_pointer_is_the_gsl3680`) | 1662 KB |

**The Zero** denies moy_ui, but its image changed: the string table lives in the spine and the recovery views read it. It was built and flashed with `board.py xiao_zero flash --build`, with headroom 309,088 B (301 KB). `GET http://moybyte-zero.local/carts.json?pin=9804` answers 200 (684 KB).

**Image budget, T-Deck:** +33,152 B net over the sprint, of 80 KiB (steps 8 and 9: +1,872 and +3,040).

**A/B, B side** (in #66's body under "The toolkit crossing A/B", painted-frame median / p90 ms):
- T-Deck: settings 30/31, files 13/13-14.
- Waveshare P4: settings 60/61 in the A side's fullscreen state, files 14/15, storybook 11/11, appearance 60-61/61-62.
- Guition S3: settings 44/45 and files 18/19. Its A side (45/46, 18/19) was taken this step on step 1's image.

No surface is slower.

**Stack and SRAM:** mp_task stack high-water is 16 B deeper than A on the P4 (7144 vs 7160) and the Guition S3 (5420 vs 5436), both fresh-boot. On the T-Deck it is 3500 after the full suite (A 3596) and 5400 after a fresh boot. Internal SRAM is unchanged within noise.

**Docs:** app_api_v1 and runtime/README checked against the code. kernel_appabi §4.1/§12 now say the reflowing compiled app is deferred. surface_model §15's "Until sprint 7" is gone. native_kernel's ui.py row is updated.

### nikola-j — 2026-10-20

**GSL3680 (Guition P4 touch) fixed in 784560e6 (2026-10-21).** The "needs a power cycle" failures recorded here since 2026-10-05 were the start-up sequence: it wrote to the chip before resetting it and cleared 0x88. The firmware upload succeeded (4587 records) but 0xB0 never read 0x5A5A5A5A. It now pulses RST first, clears 0x80 (as Linux silead.c and the Android gslX680 driver do) and retries the start-up once (MOY_GSL_TRIES 2). The board's I2C sleep also had a floor bug (5 ms waits were 0 ticks at 100 Hz). Diagnostics: `touch.gsl_sig`, `gsl_tries`, `gsl_werr`, `gsl_ms`. Board pass guition_p4: 84/1/0.

### nikola-j — 2026-11-01

Done (owner, 2026-11-01). Sprints 0-6 landed. Sprint 7 (the window managers and console.py into C) is cancelled, not deferred: sprint 4 met its memory motive, and the WMs are the code that changes most. The four canvas-path deletions left over from §3.5 moved to 245.
