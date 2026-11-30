# #246 — [tracker] Moybyte as an OS: apps in any tier ask the OS for hardware, time and background running

- **State:** CLOSED
- **Labels:** maturity:idea, area:hardware, area:carts, build:device
- **Author:** nikola-j
- **Created:** 2026-11-01
- **Updated:** 2026-11-19
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/246

## Description

**Living tracker.** Owner direction, 2026-11-01: people use Moybyte like an OS. Someone who wants LoRaWAN, sensors, motors, MIDI, a synth, internet radio or a terminal tool writes a Moybyte app in the tier they choose (Python, Lua, wasm, C) instead of flashing a single-purpose firmware, and the OS serves its hardware, timing, background running and isolation.

**The design is `docs/os_2026-11.md`** (the overview: principles, trust ladder, per-board reality, the owner's answers, the six phases with each step's verification) and its area docs under `docs/os_2026-11/`. The decisions live there, dated; this issue holds the status. Step numbers below are the overview's §7.

## Phase 1 — Python apps as processes (the early version)
- [x] P1.1 The VM-abort spike: GO (comment of 2026-11-03; prototype on branch `vmabort`, not for dev)
- [x] P1.2 The cheap fixes: brightness applied, T-Deck battery, T-Deck GPS declared (470e6b23f's parents 2d02500c5, ff9b2d4d7). Guition S3 battery ratio unconfirmed; the bar glyph does not show the level yet.
- [x] P1.3 The system log (Settings → About → System log; `log` on the dev channel)
- [x] P1.4 Clock and events, the Python half (2e08d2e42)
- [x] P1.5 The permission table and install prompt (96732c207; the Zero floor dropped, 8c2a60433)
- [x] P1.6 The cooperative scheduler: background apps, the slice, start/stop/autostart (11e1df149, f6fb2d191)
- [x] P1.7 Several apps at once (2a8a9aaf4; desk only — the T-Deck joins with P1.8)
- [x] P1.8 The task manager (6bd0d2416; hold Mic or Start opens it; T-Deck running set; minimised game paused, app full-rate)
- [x] P1.9 Notifications (6aa854ab0)
- [x] P1.10 Achievements as the first background process

## Phase 2 — hardware and media
- [x] P2.1 Shares rows and `[hardware]` tables
- [x] P2.2 Events from every source
- [x] P2.3 Leases (`machine` objects) and device APIs, LoRa raw + LoRaWAN, mic, BLE, USB host (#83), camera
- [x] P2.4 The media service (#110, #133)
- [x] P2.5 Render-ahead audio and timed lanes

## Phase 3 — the local system
- [x] P3.1 The C shell (#114–#121)
- [x] P3.2 `pkg` (59f737fba, ea32e9a3e, b5b532df4) and settings as a plain-text file (98aacd7e6)
- [x] P3.3 The recovery console: the third crash in a row boots to the recovery floor, which opens the Terminal's C face (57b2cb23c, 71cc4d5db)
- [x] P3.4 TLS: https verifies certificates on every console; the signed updater alone skips it (d2d7aa17e)
- [x] P3.5 asyncio on the cooperative scheduler (89a2e7024; on glass c3e03f3f7)
- [x] P3.6 Init restart policies: never, on-crash, always, with back-off and the strike cap (29c47ec11; on glass c3e03f3f7)
- [x] P3.7 `top` and the text editor (3253830bb, cdabc146f; #117)
- [x] P3.8 The mini-VM spike: dropped (34b27f901); Python pauses through an S3 VM stop

## Phase 4 — remote
- [x] P4.1 SSH + mDNS
- [x] P4.2 Web terminal (75f92e1e9, 3a5887e79), sealed under the device-key sign-in since 671aabf1c (the pin is gone)
- [x] P4.3 The Zero over SSH, SFTP and the web terminal (003b16225; slots +256 KB, an 18-cart roster, a 96 KiB seed reserve)
- [x] P4.4 SFTP (36708fbae)
- [x] ~~P4.5 WebDAV~~ dropped (owner, 2026-11-07): a computer mounts the tree over SFTP

## Phase 5 — the other tiers
- [x] P5.1 The Lua role binding; Lua's `io`/`os` over its files (ea7d2b7f0)
- [x] P5.2 The grant is per run, not global (2026-11-07); a return start ends every run grant (885388f3d)
- [x] P5.3 Lua and compiled runs as process-table rows (1639c3184, c38ecd732); Lua services in their own state on P4 core 0 (6b37fd6c6); WiFi hold and BLE scan as lease rows (a9aa74bbe, f6c72f5e8)
- [x] P5.4 The ELF tier: native commands by ordinal (4e9e94f82), memory and sockets (f2c76dd50), the SDK's libc with an unmodified nc and head (3c843a8ae, bf3142ac7), U-mode with PMP on the P4s (a3e255c43, a1a1f3847), user C services on the S3s (d82ed99b6)
- [x] P5.5 WASI commands in the shell (ba1eadd04, ea6720d71, 51df9ac6e, e0bf3bab6)
- [x] One service model on every tier: one event queue and one wait, the supervisor, send/on (3e53b45e8, eb0018f30); native and WASI services (48b46e9f1, 9bef29f33)
- [x] Per-game achievements: badges declared in each manifest, award/progress (185ec9692, 04a85b3cd, 42629e5b7); the Lua port as the tier-conformance test (bf803eb73)
- [x] Lua apps at parity with Lua services (fa13a2c7c)
- [x] **The batch before (on dev, f3dfa3f2e..5d298d8c6):**
  - [x] Lua and WASI services on the S3s (03d8a9710), no poll while every service sleeps (21fb755ec), service PSRAM in the PROCS share (e8796ffc4)
  - [x] Compiled-tier parity: wasm apps get messages, notify, open_with/share/pick, award/progress, at and log; WASI gets notify, award, progress and log; ELF ordinals 82/83 `moy_award`/`moy_progress` (479e6f9e6)
  - [x] The P4 failures it found: Lua-service CPU reads 0, the ELF wild-jump panic on the Waveshare, a lost GPIO tap, the `moybyte.py` code map (238d290af and the batch)
  - [x] Flood-safe messages: a per-sender queue cap answering FULL, fair bounded dispatch, award/progress coalesced at the call site (ca1f375d2); one achievements message cheap, no I/O for a repeat (909706c07)
  - [x] The dev site publishes its own Terminal-shell bundle (c78ab6a99)
  - [x] SomaFM and Swiss Jazz play in the browser: station fetches send no Referer (77602c99a)
- [x] The compiled tiers' remaining gaps (audited 2026-11-09 against native/os_calls.json; timers and alarms were already on every tier, c98c432a0, and leases plus http/lora/mic/ble are by handle in batch 4): WASI's files role, `open_app`, share/pick/item_read/item_write and the ui rows; usb, midi, camera, media, pins and multiplayer for wasm, WASI and ELF; the status item. Device handles for usb, midi, camera, media and pins are in batch 5. Compiled status items (an icon with a state, plus an optional panel; owner 2026-11-09) and the multiplayer link as a device opened by port are in batch 6. The ui rows become the linked toolkit (Next, below) **Audited 2026-11-10: every named row is on wasm, WASI and ELF** (status items e8cba6125/edd8dc266, items 257557e36, media 16e0ecc0b).
- [x] The `entries` manifest field (an app and its service share one id), and a call to start or stop an app's own service (f3f66de88..f455b6b3d, 1d3b75f46)
- [x] The SDK: the `moy-app` plugin (new, check, stubs, push) generated from os_calls.json, and moy-spec's `moy <x>` → `moy-<x>` hook; `moy-app check` infers the permissions a module's imports or ordinals need and warns about one used but not declared (owner 2026-11-09) (24719e5e2..3fa2fb57f on dev; moy-spec's hook still to land)
- [x] The Player for native apps (batch 6); core dumps (batch 6, the coredump partition on every console board); ~~libm for P4 modules~~ (0f92c4846)
- [x] The T-Deck stays down after a failed compiled load following a VM stop: the panel answers the dev channel and every press (af6b25a94); the idle shell session is freed through the stop (batch 5)
- [x] The ELF U-mode panic on the Waveshare: `moy_u_enter` stored the trap context below sp with interrupts on (238d290af)
- [x] ELF isolation hardening on the P4s (owner 2026-11-09): a generated per-call argument sweep, stack-pivot cases, a looped teardown soak, kernel canaries after every attack; plus generation-checked handles (threads, fds, sockets, mappings), a permanent check that a trap's context belongs to the current thread, and a check that a reaped process's memory is scrubbed before reuse (90da6e6d9, 384ba4f87)

## Phase 6 — the OS between apps
- [x] P6.1 Intents and MIME types (ba390fd21)
- [x] P6.2 The files model (bd4d890a9) and the sync RPC's fourth root (f5a4b0d1b)
- [x] P6.3 Clock and alarms: `moybyte.at`, cron and at (87cfe67fb)
- [x] P6.4 Connectivity events (c287cf1dc)
- [x] P6.5 USB mass storage (31bdea54e, 2ac0cbc09, 2822b83eb); the Waveshare's OTG cabling for the on-glass check is the owner's
- [x] Music playback in C (824754dd3, dd35015e1, 4f66afb3e, 97cd53384); the by-ear listen on glass is still open
- [x] Review medium items: one generated permission table, built-in app identity by origin, WiFi holders per process (391c2c4b0, eb57f46a8, d9a96770f)
- [x] Small fixes: the `age_mode` and `audio_ring` vendor fields (46cce2ba3), the simulator's `--cart` re-copy (5f1a4238e), the desk two-buffer harness mismatch (8a55a9597)
- [x] The remaining Python-only features for the other tiers (status, device APIs, leases) **Audited 2026-11-10:** the compiled tiers are done (above); left is Lua's status item (the four status rows have no `lua` names) and `docs/app_api_v1.md`'s stale claim that leases and device APIs are Python-only (Lua has held them since 1f85e13a5). **Landed in batch 13 (4684a641d):** Lua apps and services hold status items (5092f1656), and the doc is corrected.

- [x] (batch 5) A threat-model section (what the OS protects against and what it does not: the S3s' unisolated ELF tier, SSH and the webhost while on, untrusted radio input), with the app API guide
- [x] Crypto and RNG rows for apps on every tier (hardware RNG, SHA-256, HMAC, AES, and the curve operations a mesh stack needs), over the image's mbedTLS (65076d1f9; Ed25519 over vendored Monocypher in batch 5)

## Capstone
- [ ] A mesh messaging app on the T-Deck over the LoRa lease and a service: Meshtastic first (owner 2026-11-09), at the end of the sprint; needs the crypto rows, then AES-CTR/AES-CCM rows, LoRa sync word 0x2B and preamble 16, SNR/RSSI per packet **Status 2026-11-11:** the service passed on air against Meshtastic 2.7.26 (NodeInfo, PKI DMs both ways, channels, links). The window landed in batch 14. Publishing to moybyte-org/carts is next.

## Queued at the end
- [x] WASI commands in the browser's Terminal (not urgent unless something depends on it; ELF stays board-only). Landed in batch 8 (fdc9a1b5c): the page's engine runs them over the boards' adapter, the first-run question is asked at the prompt, and the here/seq os rows are served. **Audited 2026-11-10: complete**; the hop rows answer NOSYS in the browser by design.
- [x] (seeding, import/export and the skip rule moved to the VM: f1b38cd4f..61c5e32ce) The browser console keeps decisions in Python/C and its JavaScript does only I/O: audit `moy_store.mjs`, `worker.js` and `web_boot.py`, move the twins (seeding first), and a ratchet on the JS store's exports **Audited 2026-11-10: done**, ratchet `tests/test_web_io_ratchet.py`; two layout rules left in `moy_store.mjs` `walk()` (depth cap, top-level files) to move or list.

## Next (agreed 2026-11-09)
**Landing:**
- [x] **Batch 5** (on dev, bfe764cab..eb0498275; the memory-guard fixes included):
  - timers, WASI front, more device handles, the threat-review decisions, hardening, crypto hygiene, BLE keyboard picked in Settings, Ed25519;
  - waits on the S3/P4 memory guards.
- [x] **Batch 6** (on dev, eb0498275..1fc9f9c12): the 13 branches, plus services through an S3 VM stop, the on-demand music service, kernel timers, and the desk radio fix
  - compiled status items, menus by tap, the desk at P4 scale, popover reopen, the network handle, the per-port send budget, the native Player, the multiplayer link, the soft-reset sweep, the WAMR fork's flash change, media keys, core dumps, the hop wake;
  - the ELF ordinals are renumbered at landing.

**Planned work:**
- [x] (batch 6) **Services keep running through an S3 VM stop, whoever wrote them.** Lua, WASI and C services keep their pid and timers, and only Python services pause.
  - The kernel's process table is the record of which services run.
  - A call that needs Python waits until the VM is back instead of being refused.
  - The watchdog and the reaping no longer depend on the scheduler's poll.
  - Services can start on demand and exit when their work is done.
- [x] (batch 6) **Music as an on-demand system service.**
  - It starts on the first play and frees everything on stop or at the end of the list.
  - While it plays it belongs to the system, not to the app that started it.
  - Music, the status item, media keys and any app with `media` are its clients.
  - On an S3, a compiled game that does not fit beside it asks "Stop the music to play?" for any stream.
- [x] **Kernel calls off the VM's task.** Landed in batch 7 (c3bdecd07) and batch 8 (fdc9a1b5c): send/recv/log, timers, service_running, files/prefs under the store lock, the clipboard; device handles in C for gpio, pins, uart, spi, i2c, pwm, adc, lora, mic, midi (uart/usb/ble), http, usb and ble; the radio book (the kernel powers WiFi from the lease table; only the Zero's own station, the ESP-NOW link and a serving web console keep a station up); one LEDC book for machine.PWM, compiled handles and the backlight; on/at, service_stop, status items, the notify/award/progress queue and item handles. Stacking next: the media handle in C. Camera has no C driver. service_start stays a hop (consent and admission are policy). **Audited 2026-11-10: done for what it named** (the media handle in C, 16e0ecc0b). Still on the VM by nature: the shell/front hop rows. Optional: the `net` handle in C, `status_panel` parsed in C.
- [x] **One `ui.*` on every tier, in immediate mode.** Landed in batch 7 (dev c3bdecd07): `libmoyui.a` linked into native and WASI programs, rows 119/120.
  - A native or WASI program links the toolkit as a library, with its own state and its own kernel surface, which the console composites.
  - `native/moy_ui`'s run globals become per-instance.
  - The page-whole call (branch `uirows`, 241c3d2f1) was measured and is not landing.
- [x] **The T-Deck's cost while a stream plays** (Brick Siege 59.3 → 52.8 fps). **At the wall (2026-11-10):** the decoder state and stack in SRAM, 51.0 → 52.4 (#66); every lever left is under 1 ms/frame or declined by the owner (IRAM code, QIO).
- [x] **44.1 kHz stereo on the P4s.** On dev since feac27ec3 (2026-11-04): sessions mix at 22.05 kHz mono everywhere; the P4s' feeder upsamples once to 44.1 kHz stereo and adds the ring and the stereo media stream there (owner 2026-11-04). Verified by counters and host tests; nobody has listened on a P4 yet.

- [x] **Wasm hardening** (owner 2026-11-10): fuzz the WAMR fork's loader and interpreter on the host with malformed and hostile modules (both the interpreted `main.wasm` path and the AOT loader before its signature check), and an adversarial review of every import's argument checks (pointers and lengths into linear memory, handles, permissions) across the wasm and WASI rows of `native/os_calls.json`. Fixes go to the fork (`moybyte-org/wasm-micro-runtime`) and the kernel, with the fuzz corpus kept as a regression net. **Landed in batch 14 (6f1190076), fork pin 7011ffb8:** about 10 CPU-hours of libFuzzer over the interpreter (both configurations) and both chips' AOT loaders found four loader bugs, all fixed in the fork. The import review found three on our side (a WASI absolute path read past its length; a par item reaching app rows; a timed lane reaching ui rows), all fixed. The corpus and reproducers replay in `tests/fixtures/wasm_fuzz/`.

## Owner hardware
- [x] The C6 cable flash (moved to #257, 2026-11-11)
- [x] The Waveshare OTG cabling for the USB drive check (moved to #257, 2026-11-11)
- [x] The Guition P4's high-speed connector (moved to #257, 2026-11-11)

## Evidence so far
- Several MicroPython instances: the 2026-11-03 spike comment below (variant A's GC lands in the foreground frame; variant B stalled and reset the P4). Decision: Python apps run in the shell's one VM.
- Interpreters for isolated Python (pocketpy, PikaPython, Snek, RustPython): researched 2026-11-03; MicroPython kept.











### Before the sprint release
- [x] Flash the Waveshare P4 from the dev site's browser flasher at 3 Mbaud (a6dbced8e moved the page to 3 Mbaud untested; if it fails, revert the page to 921600 and relax `tests/test_site_flash.py`) **Done 2026-11-11 (owner):** 7,890,240 bytes in 67.6 s at 3 Mbaud. The page's closing RTS reset left the board dark until a reset (being fixed). The Flash button itself was hidden on both sites by the hero's `.go` rule, fixed in de31a4845.

## Comments (85)

### nikola-j — 2026-11-02

## §7 step 4 spike: several MicroPython instances (2026-11-03)

Branch `worktree-pyswap`, commit `8928e38a2` (spike only, not for dev): `native/moy_inst` (the embedder) and `experiments/py_instances/` (the variant-B py/ patcher, the bench/frame/census scripts). Waveshare P4 (`p4`), images built from dev `94541e6`; the host is the unix port in the boards' object model (32-bit, REPR_C, one GIL). No S3 was flashed: another session was building and passing both S3 images while this ran.

**Variants as built**
- **A: state swap by copy.** No change to `py/`. A switch copies the running `mp_state_ctx` out to its slot and the next one's in, on the caller's task. Each instance gets one fixed gc area plus a ctx slot in internal SRAM.
- **B: per-task state pointer.** `py/` reaches the state through `__thread mp_state_ctx_t *mp_state_ctx_ptr` (local-exec TLS: `tp`-relative on the P4). A switch is a pointer store, and `spawn()` runs an instance on a FreeRTOS task of its own.

### Numbers

| # | what | host A | host B | P4 A | P4 B | how |
|---|---|---|---|---|---|---|
| 1 | `sizeof(mp_state_ctx_t)` | 1416 B | 1416 B | **2144 B** (thread 36, vm 1420, mem 688) | same | `moy_inst.info()`. On the board it carries the native modules' root pointers and the gc run hints. |
| 1 | switch round trip (in and out) | 91 ns | 13 ns | **15.8 µs** | **0.56 µs** | `moy_inst.swaps(i, 10000)` |
| 2 | live floor, empty instance | 96 B | 96 B | 96 B | 96 B | `collect()` → `gc_info.used` |
| 2 | live floor after `import cart_api, device_canvas` | 61 KB (.mpy loaded into RAM) | 61 KB | **11.0 KB** (frozen) | 11.0 KB | same. 14 modules in `sys.modules`. Import takes 12 ms on the P4. |
| 3 | GC pause in an instance at 11 KB live (512 KB area, PSRAM) | 88 µs | 89 µs | **1.46 ms** | 1.48 ms | `gc_collect()` timed in C, median of 5 |
| 3 | … at 78 KB live | 111 µs | 106 µs | **3.2 ms** | 3.4 ms | |
| 3 | … at 218 KB live | 180 µs | 180 µs | **7.4 ms** | 8.0 ms | |
| 3 | same at 43 KB live, area in internal SRAM vs PSRAM | | | | 2.64 vs 2.63 ms | B spawn loop: the pause is not PSRAM-bound |
| 3 | the shell's own collection, for scale | | | 71 ms at 773 KB live (5 areas, 1 MB) | | `gc.collect()` timed from the dev channel |
| 3 | does another instance's collection land in the foreground frame? | | | **yes, by construction**: PERF `gc=1/7765/7765` in a shell frame | not on the same task, but see row 8b | |
| 4 | app → shell role call (synchronous switch there and back) | 432 ns | 349 ns | **27.5 µs** | **13.7 µs** | 1000 × `moy_inst.call(0, "role", k)` from inside the instance. The queued design adds up to one shell step on top. |
| 4 | shell → app step (call `step(k)`) | 2 µs | 2 µs | 46 µs median, 211 µs max | 31 µs median, 197 µs max | 200 steps |
| 5 | heap over a session | 1 area of 512 256 B before and after 20k garbage dicts | same | **1 area of 524 284 B before and after 200k garbage dicts**, live 12.0 KB after | same | `gc.areas()` in the instance |
| 7 | stop of one instance (`gc_sweep_all` + `mp_deinit` + free) | 64 µs | 96 µs | **0.7 to 1.1 ms** | 1.1 ms | `moy_inst.free(i)`. Two instances made, checked isolated (`x` differs), stopped, made again. |
| 8 | B's indirection, Python-heavy microbench (best of 7) | not measurable (x86 `fs:`) | | calls 98.9 ms, excs 39.1 ms | calls 106.0 ms (**+7.2%**), excs 41.9 ms (**+7.1%**) | `experiments/py_instances/micro.py`. Its allocs/globs rows are polluted by the shell's own 70 ms collections and are not used. |
| 8 | B's indirection, #66 rows, PERF `--diag --uncap` | | | dev: Brick Siege 58.0/58.0, Lua 67.0/66.5 fps | B: Brick Siege 58.5/59.0, Lua 66.5/66.5 fps | **within noise, well under the 1.5 ms bar.** Image +/-32 B against A. |
| 8a | A: an instance stepped in every shell frame (60 dicts a step, 130 KB live) | | | Brick Siege **58 → 54–55 fps** (about +1.0 to 1.3 ms/frame); 57.5 once disarmed | | `frame_a.py` wraps `ws.frame` |
| 8b | B: an instance on its own core-0 task while Brick Siege runs | 27→27 µs median shell frame, max 1.5 ms | | | **58 → 21 to 41 fps; HITCHes of 150 to 1360 ms in the shell's `inputs`/`frame`/`tail` stages; task-WDT reboot (mp_task starved) twice** | `bmatrix.sh`, LOOP/HITCH lines. Same at task prio 0/1/5, heap in PSRAM or internal SRAM, with or without allocation. **An idle (blocked) instance costs nothing**: LOOP stays 17.2 ms. |

Row 8b is not root-caused. Ruled out on glass:
- a shared GIL: `where()` shows distinct ctx and GIL addresses per task;
- priority;
- heap placement;
- the instance's allocation or collection: a pure-bytecode spin reproduces it.

With the VM's GIL bounce off (`GIL_VM_DIVISOR 0`), a spinning instance gets mp_task's watchdog fired while CPU 1 runs a `pthread` task. Something in the port, shared across cores, starves the shell while another VM executes bytecode.

### 9. How many fit
- **P4.** At the desk: PSRAM 22.7 MB free of 32 MB, largest block 22.5 MB. Internal SRAM: 275 KB free. An instance costs:
  - its area: 256 to 512 KB of PSRAM is enough for an app at 11 to 220 KB live;
  - its ctx: 2.1 KB of internal SRAM;
  - for B, a 16 KB task stack in internal SRAM.

  Memory allows tens of instances. The limit is time: under A each collection is 1.5 to 8 ms inside the foreground frame.
- **S3.** THE SHARES give Python 3 MiB of PSRAM, which the shell's heap already holds, and the cart's floor is 4 MiB with a 3 MiB largest block. An instance's fixed area has no line to come from. **No instance beside the shell** (§5's row stands).

### 6. Statics outside `mp_state_ctx` (P4 image, `experiments/py_instances/statics.py` over the build's objects)
| static | where | A | B |
|---|---|---|---|
| thread list `thread`, `thread_mutex`, `thread_entry0` | `ports/esp32/mpthreadport.c` | harmless: `mp_thread_gc_others` scans the shell's thread stacks and their pointers fail VERIFY_PTR in another heap. Python threads in an app instance must be refused (a waiter on a swapped-out GIL would be corrupted by the copy) | per-instance thread list needed; ctx inheritance in `mp_thread_create` (port, about 4 lines each port) |
| pin IRQ handlers (root pointer) + one GPIO ISR, timers (`machine_timer_obj_head`), PCNT, I2S, UART objs | `machine_pin.c` etc. | the ISR schedules into whichever instance is active: hardware callbacks shell-only | the ISR reads the interrupted task's TLS: same, shell-only |
| `socket_events_head` (static list of heap socket objects), polled from every `sleep_ms`/event hook | `modsocket.c` | cross-instance callback calls: sockets shell-only, or a per-instance list | same, plus a data race |
| BLE (`MP_STATE_VM(bluetooth)` but NimBLE host global), ESP-NOW singleton, WLAN/LAN static objects | port | shell-only | shell-only |
| `native_code_head` (native-emitter code list, freed all at once) | `main.c` | `esp_native_code_free_all` on an instance stop would free the shell's: needs per-instance tracking or no `@native` in apps | same |
| gc meters `moybyte_gc_pause*` | `py/gc.c` (our patch) | shared: PERF `gc=` counts the instances' collections (seen on glass) | shared and racy |
| `mp_asyncio_context` | `extmod/modasyncio.c` | asyncio in two instances cross-wires | same |
| VFS mount table | in the ctx | an instance starts with **nothing mounted** (seen on host); frozen imports work, files need a mount per instance | same |
| `sys.modules`, `sys.argv`, `__main__` | const tables naming `&MP_STATE_VM(...)` | correct (the global's address is constant) | **point at the shell's** (seen: an instance's `len(sys.modules)` = 173, the shell's). Needs attribute delegation, about 20 lines in `py/` |
| native modules' root pointers (moy_loop upcalls, moy_glass, moy_ui, moycore, moy_input, moy_play) | in the ctx | per instance; the kernel calls them with the shell active, which holds under A | per instance |
| native modules' C state (canvas, glass, theme, text, player, store, wasm, moycore) | `native/*` .bss | one process-wide device: time-sliced, so no race; access is a grant question | **unsynchronised from another core**: every moy_* call from an app task races the shell |

### 7. Stop path
`moy_kernel.c`'s VM stop extends: an instance's stop is its own `gc_sweep_all` + `mp_deinit` + area free (measured above). The whole-VM stop must first stop every instance, and must skip its `esp_native_code_free_all`/pin-sweep side effects for instances that own none. Under B the instance's task deinits itself.

### Patch size ("embed, not fork")
- **A:** **0 lines in `py/`**. The embedder is `native/moy_inst/moy_inst.c` (478 lines with B's half and the bench verbs). Before shipping it also needs:
  - a per-instance no-growth gate in the port's `gc_get_max_new_split` (`ports/esp32/gccollect.c`, about 3 lines). The prototype's areas did not grow because they collect first, but nothing enforces it;
  - refusing threads, sockets, hardware IRQs, asyncio and `@native` in app instances.
- **B:** `py/mpstate.h` +16, `py/mpstate.c` +6, `py/runtime.c` 1 changed, `py/modsys.c` 2 changed. That is 25 insertions and 3 changed lines in 4 files, plus 2 board defines; local-exec TLS is needed or the link fails on `.got.plt`. Shipping it would also take:
  - `sys` delegation, about 20 lines;
  - thread ctx inheritance in each port's `mpthreadport.c`;
  - per-instance thread lists;
  - and the unexplained cross-core stall (8b).

### Go / no-go
- **A, P4: conditional go for a FOREGROUND app instance only.** The switch, live floor, role call, stop and isolation work, and the patch is pure embed. The cost is every collection of a stepped instance landing inside the shell's frame: 1.5 ms at 11 KB live, 3 ms at 80 KB, 7–8 ms at 220 KB, against the 1.5 ms bar. That makes a Python *background service* a no-go under A; it is q11's answer. A per-frame step cost about 1–1.3 ms/frame in the test above. A pointer switch (B's `py/` patch with a plain global pointer) would cut the 15.8 µs switch to about 0.5 µs, if the copy ever matters.
- **A, S3: no-go.** No share line for a second area.
- **B, P4: no-go as it stands.** The indirection itself is cheap (+7% on call-heavy bytecode, invisible on Brick Siege and its Lua twin). But a running instance on the other core stalls the shell for up to 1.4 s and has reset the board via the task watchdog, cause not found. On top of that, every native module is unsynchronised against a second core, and the patch reaches into `py/` and both ports.
- **B, S3: no-go** (memory as for A, and the same concurrency).

This supports q21's shape (the shell plus one foreground Python app, and background work in Lua/wasm/C). If the owner keeps §2.7, A on the P4s for foreground apps only is what the numbers allow.

### nikola-j — 2026-11-03

## P1.1, the VM-abort spike (2026-11-03): go

Prototype on branch `vmabort` (d4e5dbd62, not pushed): `native/moy_kernel/modmoy_guard.c` (module `moy_guard`), `MICROPY_ENABLE_VM_ABORT` on for the T-Deck, the Waveshare P4 and both host builds, the spike's background apps on the service upcall in `device/desktop_spine.py`, and `tests/test_vm_abort.py` on the boards'-model desktop MicroPython. Our builds did NOT have the abort before this (no `VM_ABORT` in any mpconfigport, mpconfigboard or patch; upstream defaults it to 0).

### Mechanism
`moy_guard.call(fn, budget_us)`: `nlr_push` + `nlr_set_abort(&nlr)` around the callback, a one-shot timer (`esp_timer` on the boards, `setitimer`/SIGALRM on the host) whose callback is `mp_sched_vm_abort()`. The VM sees the flag at its next pending check (every backward branch, and the esp32 port's sleep poll) and `nlr_jump_abort` goes straight to the guard's buffer, past every Python handler in between. The guard answers `moy_guard.ABORTED` and the shell's loop continues.

### Q1: does it stop the callback, does the shell survive? Yes, on host, T-Deck and P4
| case | T-Deck | P4 |
|---|---|---|
| `while True: pass`, 20 ms budget | aborted, 20.1 ms wall | aborted, 20.1 ms |
| allocating loop | aborted, 20.1 ms | aborted, 20.5 ms |
| loop catching `BaseException` with a `finally` | aborted; `finally` never ran | same |
| `time.sleep(10)` | aborted, 24.0 ms wall | aborted, 29.2 ms |
| abort inside a `micropython.schedule`d callback | the scheduler runs again (the guard unlocks it) | same |
| two runaway bg apps (spin every 2 s, allocating spin every 3 s) under Brick Siege, 16 s | 27 aborts, cart kept running, desk answered after | 22 aborts, same |

Landing latency (timer fire to guard): usually 9-20 µs; **max 202 ms on the T-Deck, 78 ms on the P4**, when the allocating loop was inside a collection: the abort lands only when the collection ends. The frame hitch for a runaway is budget + up to one GC pause (HITCH tail=245-253 ms T-Deck, 106-130 ms P4, at a 50 ms budget).

### Q2: cost, and what the abort leaves
Per op, in C (`moy_guard.bench`): timer arm+disarm **7.4 µs T-Deck / 4.0 µs P4**; abort point (push, set, pop) 1.9 / 0.18 µs; a whole guarded call of a C no-op 10.7 / 4.8 µs. From Python, `fn()` vs `moy_guard.call(fn, b)`: 9.0 → 21.4 µs T-Deck, 3.3 → 12.5 µs P4 (**+12 / +9 µs per callback**).

The VM-abort build itself (one more flag test per backward branch), PERF diag on, LOOP ms, dev → spike with no app:
| row | T-Deck | P4 |
|---|---|---|
| Brick Siege | 20.9 → 21.1 (48 → 47 fps) | 17.1 → 17.2 (58 → 58) |
| Letter Blitz | 22.95 → 23.7 (43 → 42) | 21.9 → 21.8 (45 → 46) |
Within run-to-run noise (the two-app runs below read 20.9-21.4 on the same image), far under the 1.5 ms bar. Image cost about 3 KB of headroom on each.

Left behind: a `with lock:` stays HELD (`lk.locked()` True); `finally`/`__exit__` never run, so a file stays open until its finaliser (or the stop's `gc_sweep_all`) and a half-written buffer is whatever reached the file; the callback's garbage is collectable (5 aborted allocating loops left < 100 B after a collect); the scheduler lock (`mp_sched_run_pending` sets LOCKED before the callback) and `gc_lock_depth` must be restored by the guard, which it does. The GIL is not an issue: the abort lands on the main thread, which holds it. The shell's own state is at risk only if the callback was inside shell code it called (a `moybyte.*` verb) when the timer fired.

### Q3: threads. The abort does NOT reach another thread
`mp_handle_pending` takes the abort only `if mp_thread_is_main_thread()` (py/scheduler.c), and the abort point is VM-global (`MP_STATE_VM(nlr_abort)`), so a thread's own spin is never aborted and `call()` from a thread would point the main thread at another stack (the guard refuses it). A spinning `_thread` does not freeze the shell either: under the GIL it costs the frame ~1 ms on the T-Deck (Brick Siege 20.9 → 21.9 LOOP ms) and ~0.25 ms on the P4, and gets little CPU itself.

What works instead, prototyped: `moy_guard.thread(fn, args)` as the `_thread` entry registers the thread's state and its own nlr buffer; `moy_guard.kill(ident)` posts a SystemExit to that thread's `mp_pending_exception`, and a link `--wrap=mp_handle_pending` unwinds it straight to the entry's buffer, past the thread's handlers. On host, T-Deck and P4: a spinning thread and one catching `BaseException` in a loop both ended at their next pending check; a thread **blocked in C** (`lock.acquire()` with no timeout; likewise a socket read without a timeout) did not end until it ran Python again (it ended once the lock was released). So a close held by a thread that ignores the stop ends once the kill takes it, unless the thread is blocked in C; that case needs the VM stop (`mp_thread_deinit` vTaskDeletes threads).

### Q4: two background Python apps alive (100 ms ticker with a 64-key dict, 1 s logger with a 32-row ring), from boot
| | T-Deck dev | T-Deck 2 apps | P4 dev | P4 2 apps |
|---|---|---|---|---|
| Brick Siege LOOP ms | 20.9 | 20.9 / 21.4 | 17.1 | 17.4 / 17.45 |
| Letter Blitz LOOP ms | 22.95 | 23.0 / 23.1 | 21.9 | 22.0 / 21.9 |
| loop tail ms (the service upcall) | 0.0-0.1 | 0.4-0.8 | 0.1-0.2 | 0.3-0.4 |
| Letter Blitz `gc=` (1 collect a 16 s run) | 205 / 207 ms | 227 / 227 ms | 180 / 176 ms | 192 / 193 ms |
| census `after`: live / held | 911,856 / 2,095,556 | 915,648 / 2,095,556 | 946,416 / 2,095,860 | 950,224 / 2,095,860 |
| census `fresh`: live | 808,416 | 811,680 | 768,304 | 771,648 |

The apps add 3.3-3.8 KB live and no gc area. The one collection a Letter Blitz run takes was 10% longer on the T-Deck and 7% on the P4, in both runs on each board.
Collections over the census session (count / total / longest): T-Deck dev 43 / 5.49 s / 214 ms, with the apps 44 / 5.58 s / 217 ms; P4 dev 77 / 5.18 s / 118 ms, with the apps 56 / 3.50 s / 118 ms (the session's own collections vary run to run).

### nikola-j — 2026-11-03

**P1.4 landed on dev (c2a5d899a..2e08d2e42).**

- **What landed:**
  - A 16-byte event record, `native/moy_input/moy_event.h` (version 1).
  - A ring per input source, with POLL/FIFO provenance. No ISR source exists yet.
  - Readers with their own cursors and a kind mask. A reader that misses records gets a LOST record.
  - `moybyte.events(into)`, which allocates nothing.
  - `moybyte.on/every/after/cancel`, and the `WAKES.due/call` hook for P1.6.
- **A/B against dev bda366484, measured with PERF --diag and LOOP medians:** every row is within noise.
  - T-Deck: Brick Siege 48.0 / 48.0 fps, Brick Siege Lua 60 / 60, Jet Teapot 20.0 / 19.5.
  - P4: Brick Siege 59 / 58, Brick Siege Lua 67 / 67, Jet Teapot 27.5 / 28.0.
  - The inputs stage moves by at most 0.1 ms.
- **T-Deck internal heap, WiFi + BLE up, Brick Siege running:** within 16 B of dev.
- **Lost taps on the P4:** every P4 touch path is polled. Instead, 25 scripted taps arrived as 25 down + 25 up with 0 LOST. An overflow produced the expected LOST record. The new on-glass test passes on the T-Deck and the P4.
- **Board pass:** T-Deck 93/1/1 and P4 100/1/0. The single T-Deck failure was the SD squeeze test's premise; it was fixed in a0806afec and then passed alone.
- **The Zero's image floor:** moving the event code into C grew the browser bundle, which put the Zero's image 3.9 KB under its 200 KB floor.
  - The fix: the browser build now leaves out moy_input's board drivers (2e08d2e42). The bundle shrinks by 4.4 KB gzipped, and the Zero's headroom is now 205,328 B.
  - **That is only 528 B over the floor.** The next cut available is the loop stage functions in the browser build.

### nikola-j — 2026-11-03

**P1.6 landed on dev (11e1df149, f6fb2d191).**

- **The guard:** `moy_guard` (VM abort) is on all four console boards and both unix builds.
- **The scheduler:** it runs once a frame in the loop's tail upcall, and only while a wake exists.
- **The slice:** a background callback gets the frame's slack, and never less than `MOY_BG_SLICE_US` = 1 ms.
- **Overruns:** a callback overruns past 20 ms, not counting GC time, and is aborted at 300 ms. The first overrun is a warning; later overruns and aborts are strikes, and 3 strikes suspend the process.
- **Services:** a `"type": "service"` cart can be started and stopped. Stopping sends TERM through `moy_stop`, then KILL (exit 137) after `MOY_SERVICE_STOP_MS` = 2 s.
- **Autostart:** a service holding `autostart` starts at the first drawn frame.
- **Log lines:** every service event writes an OS-log line.
- **Board pass:** T-Deck 95/1/0, P4 101/1/0.
- **Preflight:** green.
- **Perf A/B:** on #66.

**A design point for the owner.** The owner's answer said Python *pauses* across an S3 VM stop, with its timers and events delivered afterwards. That cannot happen as stated, because the stop ends the VM's heap. Instead, a Python service is stopped (TERM) before the VM stop and started again after it:
- its timers start afresh;
- input that arrived during the stop is not delivered.

`processes.md` §5 describes what is built. Row 17 of the overview still has the owner's wording until the owner confirms the change.

### nikola-j — 2026-11-03

**Owner answers (2026-11-03, after P1.7 landed)**
- **The VM stop:** a Python service that is stopped before the VM stop and started again after it is acceptable. Row 17 of the overview will be reworded to match. The mini-VM spike stays as P3.8.
- **Minimised carts:**
  - A game is **paused**: no `update`, no `draw`, and the game gets `_minimise`/`_restore`.
  - An app (`"type": "app"`) gets **full-rate** `update` and no `draw`.
  - This replaces the 10 Hz rate that P1.7 built.
- **The T-Deck:**
  - The T-Deck gets a running set of its own, with a "minimise" row on the pause card.
  - **Holding Mic opens the task manager.** From there you can switch between running apps, go home, or close one.
  - Both are folded into P1.8.

### nikola-j — 2026-11-04

**P2.1 landed** (b891aac54): per-board shares rows (`MOY_SHARES_LINES`), `moy_shares.c` take/give/kill_below, admission counting the PROCS row, and `[hardware]` in every board.toml.

**Spike: the shares budget.** heapcaps over three fresh boots per board (PSRAM free / largest block; internal free (low-water); DMA low-water). Raw samples are in the hand-back.

| board | desk | desk + WiFi | Brick Siege | Doom |
|---|---|---|---|---|
| Waveshare P4 | 22,755,232 / 22,544,384; sram 274,871 (264,039); dma 231,575 | sram 269,499 | 21,620,320; sram ~250,560; dma 207,347–207,687; gc → 2 MiB | 18,599,324 |
| Guition P4 | 12,775,644–13,021,132; sram ~187,500; dma 133,227–133,587 | 12,710,024; sram ~182,080 | 11,431,260; dma 115,887–116,135 | 8,410,248 |
| Guition S3 | 5,277,304–5,310,092 / 5,242,880; sram 87,395–87,547; dma 79,679–79,831 | sram 42,923; dma 35,207 | 4,023,052 / 3,997,696; sram ~29,555; gc → 2 MiB | 1,268,832 |
| T-Deck | 4,788,612–4,798,020 / 4,718,592; sram ~124,970; gc already 2 MiB | 4,699,204 / 3,735,552; sram ~80,197 | 4,612,860; sram ~47,769 | 1,760,420 |

**Rows (KiB):**

| board | PROCS | MEDIA | RINGS | ELF | LANES |
|---|---|---|---|---|---|
| tdeck | 4096 | — | 16 | — | — |
| guition_s3 | 4096 | — | 16 | — | — |
| p4 | 7168 | 1024 | 256 | 2048 | 256 |
| guition_p4 | 7168 | 512 | 256 | 1024 | 256 |

**Findings:**
1. After any Brick Siege run the Guition S3's desk keeps 4,023,060 free, which is 171,244 under the 4 MiB cart floor. Only a VM stop recovers it.
2. The S3s' PSRAM outside the gc heap (~1.97 MiB on the Guition S3, ~1.43 MiB on the T-Deck) is more than the 1 MiB native share. What holds it is not yet accounted for.
3. Brick Siege doubles the gc heap to 2 MiB on every board, and it never shrinks.

**Open, owner 2026-11-04:** the S3s have no MEDIA, ELF or LANES rows. A RAM accounting of the S3s is running now. If it frees room, they get a MEDIA row (the 22.05 kHz mono stream from owner answer 15). If not, the S3s are the "one running thing" tier.

### nikola-j — 2026-11-04

**On dev at f6c5dd8f8:** P2.2, the first half of P2.3 (the leases), the S3 RAM work and `ws.frame_state`.

**The P2.2 lost-tap spike (both P4s).** The board's highest lease pin is looped back and toggled 400 times at 2 kHz while the frame collects its heap.
- With a 512-record ring, all 400 edges are read, with levels alternating and stamps 500 µs apart. Nothing is lost.
- With a 32-record ring, 32 records are read, plus one LOST record of 368. The source counts 368.
- In one full Waveshare P4 suite, the test's timing bound failed: one gap was 149 µs against the 300 µs minimum, and no edge was lost. It passed 3/3 alone and in a suite-only rerun. Watching it.

**A P2.2 regression found on glass, and fixed.** The S3s' idle desk lost 368 B of internal SRAM: 256 B of ISR text in IRAM, plus 112 B of edge-slot .bss. Now the ISR writer goes in IRAM only where `[input] isr_iram = 1` (both P4s), and the edge slots are allocated at the first open. T-Deck idle internal free: P2.1 125,007 → P2.2 124,639 → fix 124,991. The wasm idle guard's floor is 124,743, so the margin is now about 250 B.

**Not explained: the Guition P4's 68 B soft-reset drift.** Twice, in about 171 full-suite cycles, a single kstop cycle read 68 B low and the next cycle read back at the baseline. That means the bytes were given back, so this is not a leak. About 240 targeted cycles did not reproduce it. If it comes back, the next step is to capture `multi_heap_info` block counts.

**S3 RAM accounting (heap trace of both S3s).** Two owners explained the 171 KB shortfall below the 4 MiB cart floor that the Guition S3's desk had after Brick Siege:
1. The gc heap grew by 1 MB in one step. It is now capped at 512 KB (`MOYBYTE_GC_GROW_MAX`).
2. The fold's 150 KB snapshot stayed allocated after the run. `release_fold` now frees it.

PSRAM free, P2.1 → now (Guition S3 / T-Deck, WiFi up):

| | Guition S3 | T-Deck |
|---|---|---|
| under Brick Siege | 4,023,052 → 4,547,344 | 4,612,860 → 5,137,116 |
| after it | 4,023,060 → 4,701,004 | 4,514,536 → 5,038,828 |
| under Doom | 1,268,832 → 1,946,888 | 1,760,420 → 2,284,712 |

The Guition's desk is 507 KB above the floor again. Turning keyboard input off on the Guition S3 now also skips BLE at boot, which saves about 47 KB of internal SRAM.

**Shares rows proposed for P2.4:**
- T-Deck: MEDIA 192 KiB, LANES 64, ELF 256.
- Guition S3: LANES 64, ELF 256, MEDIA absent.

So the Guition S3 stays the one-running-thing tier for media.

### nikola-j — 2026-11-04

**P2.3 part one is on dev at bcd55def2: http, mic, lora and ble.**

**What was verified:**
- http: GET returned 200 on the T-Deck and the Waveshare P4. https is refused (errno 93) until P3.4.
- mic: live PCM on the T-Deck and the P4.
- LoRa: raw TX completes on the T-Deck.
- LoRaWAN: a join and an uplink, including a confirmed one, pass on the host against a separately written network server.
- Four-board pass and preflight are green.

**Not verified yet:**
- [ ] LoRa round-trip over the air: raw packets with a second radio, and a LoRaWAN join with a real gateway. There is no second radio here, so this needs the owner's hardware.
- [ ] Which ES7210 input is the T-Deck's microphone (needs a sound source).
- [ ] BLE connect, read, write and subscribe on air. App scans collide with the keyboard's scanning. P2.3c builds the shared scanner and verifies these.

The LoRa frame-cost numbers are on #66.

### nikola-j — 2026-11-04

Correction to the LoRa item above: the Zero (XIAO ESP32-S3) has a LoRa radio (owner, 2026-11-04), so the raw round trip can run here. Its board.toml doesn't declare the SX1262 yet. Queued after P2.3c, as its own step: declare the Zero's radio, then send raw packets from the T-Deck to the Zero and back. The LoRaWAN join still needs a real gateway.

### nikola-j — 2026-11-04

**P2.3 is done; its second half is on dev at 92168f028.** It has:
- BLE scanning shared with the keyboard machine;
- the recording indicator;
- the `usb`, `midi` and `camera` device APIs.

Four-board pass and preflight are green.

**Verified on glass:**
- An app scan runs while the keyboard machine scans: the T-Deck heard 8 devices and the Waveshare P4 heard 16. Before this change, every scan on the P4 ended EBUSY.
- An app connected to an iPhone and read its 0x2A00 (`b'iPhone'`). Subscribing was refused with an ATT error (iOS wants encryption), and the peer's disconnect ended the session cleanly.
- The recording indicator appears over a game on the T-Deck and above the clock on the P4.
- The USB host is up on both P4s with no device attached.
- MIDI over a leased `uart1` on the Waveshare P4: notes sent, a stray data byte refused with EINVAL, and the lease given back on close.

**Still needs a real device (the BLE item is carried over from the first half's list):**
- [ ] A BLE write and a notification against a peripheral that cooperates.
- [ ] A USB HID or CDC device on a P4. Also confirm which physical socket is the high-speed host port, and that it supplies VBUS.
- [ ] A MIDI instrument on uart1, over USB-MIDI, and over BLE-MIDI.
- [ ] LoRa raw round trip between the T-Deck and the Zero, which has a radio. Running next.

**Not built:**
- Routing a USB keyboard or mouse into the console's own input (#83).
- `ble.connect` to a peer not seen in a scan: it assumes a public address.
- A camera driver: no board has a sensor fitted.

### nikola-j — 2026-11-04

**LoRa raw round trip verified over the air, T-Deck ↔ Zero (9a4b6ac14).**

The Zero's radio is a Wio-SX1262, confirmed over SPI before declaring it. Its pins are now the `lora` row in the Zero's board.toml: D8–D10 leave the GPIO allowlist. `moy_lora` now drives a radio that has its own bus.

**Settings:** 868.1 MHz, SF9/125 kHz, 32-byte payloads checked byte for byte, boards on the same desk.
- **Bursts:** every burst arrived intact both ways, with the T-Deck at its desk and running Brick Siege. Each burst was 25/25; one Brick Siege run was 80/80.
- **Ping-pong:** 20/20.
- **Far end:** both an independent SX1262 script and the Zero's own `moy_lora`.
- **Signal:** RSSI about −35 dBm, SNR 10–12 dB.

**Flush cost with RX active:** Brick Siege runs at 59.1 fps (worst 58) with the radio idle, and 58.8 fps (worst 57) while the radio receives a packet every 254 ms. That is within noise. Under the game, a radio SPI command waits about 0.8–1.1 ms on average for a band gap, 5 ms at worst.

**Still open:**
- [ ] A LoRaWAN uplink through a real gateway.
- [ ] Range and other SF/BW settings.
- [ ] A soft reset doesn't close the native device drivers (lora, mic): the old owner keeps the radio across a VM soft reset. This needs a kernel soft-reset sweep; it goes to the phase that owns VM stops.

### nikola-j — 2026-11-04

**P2.4, the media service, is on dev at 84c171082.**

**What it does:**
- One background stream for one process: an ICY stream, a file, or an M3U/PLS playlist. MP3 is decoded by minimp3, which is vendored.
- Verbs: play, pause, resume, stop, volume, now, next and prev.
- The stream is ducked to a quarter while the focused app makes sound.
- A second process gets EBUSY, and a process's end stops its stream.
- The system menu shows "Stop music" while a stream plays.

**THE SHARES:**
- T-Deck: MEDIA 192 KiB, ELF 256, LANES 64.
- Guition S3: ELF 256, LANES 64, MEDIA absent, so `moybyte.media` is None there.

**Verified:**
- **Host:** ICY now-playing text and playlist next/prev. A 1 kHz loopback decodes at 1000 ±10 Hz, and the duck ratio is 0.25 ±0.03.
- **A stream through app switches on the Waveshare P4:** Bullet Storm, then Settings, then the desk. 1,114,624 frames played with starved 0, and the title moved along with the stream.
- **Internal SRAM:** the service itself adds 356 B, given back at close. A playing radio stream dips the T-Deck's internal low-water by 2,296 B, which is within the 4 KiB rule. The sound output's I²S DMA is set up once per boot like any sounding cart's: 11.5 KB on the T-Deck, 24.9 KB on the P4.
- **PERF A/B:** numbers are on #66. On the P4 the stream costs nothing. On the T-Deck it costs about 11%.

**Open:**
- [ ] The T-Deck's cost while a stream plays: Brick Siege 59.3 → 52.8 fps. Draw and render each grow about 2 ms, which looks like PSRAM contention from the decoder's state and stack.
- [ ] 44.1 kHz stereo output on the P4s: every board still mixes 22.05 kHz mono.
- [ ] Media keys, and an on-glass stop control in kernel chrome.
- [ ] Nobody has listened to it yet: it was verified by the decoded/played/starved counters, with the T-Deck at volume 0.

### nikola-j — 2026-11-04

Correction to my P2.4 notes and the S3 rows I proposed: the Guition S3's absent MEDIA row was **not** an owner decision. The owner's call was conditional: media on the S3s if the RAM allows. The RAM allows it: after Brick Siege the desk is 507 KB above the floor, and the row would be 192 KiB. What keeps media off today is that the board has no audio. It has a 2-pin speaker header, but the amp and its pins are unverified (its README, stage 5). Once a speaker is attached and audio is brought up, the Guition S3 takes the T-Deck's MEDIA row (192 KiB). The board.toml text is corrected in 3fab4e117.

### nikola-j — 2026-11-04

**Owner decision (2026-11-04): P4 audio uses two rates.**
- Sessions (the synth and sample voices) keep mixing at 22.05 kHz mono, so a cart sounds the same on every board.
- On the P4s only, the feeder upsamples that mix once to a 44.1 kHz stereo block, and the render-ahead ring and the media are added at 44.1 kHz, with media in stereo.
- The T-Deck, the Guition S3, the host and the web stay 22.05 kHz mono. The T-Deck has one mono speaker and no internal SRAM left for a larger I2S DMA ring.

The alternatives were rejected: rendering the synth at 44.1 kHz would cost about 2× its CPU and change the timbre of its noise against the 22.05 kHz reference.

### nikola-j — 2026-11-04

**P2.5 is on dev (85efc2d7d), and Phase 2 is done.**

**Render-ahead ring at an app-chosen depth.** A compiled cart sets it with the manifest's `audio_ring`; Python uses `moybyte.snd_*`. A deep ring comes from the RINGS row. Starved samples over 10 s at each depth, on the Waveshare P4 and the T-Deck, for both wasm and Python:

| ring | starved |
|---|---|
| 256 frames | ~65% of output |
| 4096 frames | 0 |

I2S underruns were 0 in every run.

**Timed lanes on the P4s** (`moy_audio`/`moy_timer`, AOT and interpreted):
- A frame with both lanes running: 9.0/9.1 fps, against 9.2/9.2 without.
- A runaway lane is struck at 10.98 ms with its ring muted, while the timer lane and the cart keep running.
- Lane call cost: AOT up to about 0.2 ms, interpreted about 1.4 ms.

**The T-Deck's stream cost has a verdict:** it is the MP3 decode itself, reaching core 1 through the shared cache and memory bus. Decoding in bursts, moving the stack and building at `-Os` changed nothing. Decoder state in internal SRAM bought about +1.3 fps for about 30 KiB, far over the 4 KiB rule. Stopped there. The A/B table is on #66.

**Built differently from the design:**
- The ring is the mix's `moy_stream` under the mix lock, not a lock-free SPSC ring.
- Lanes are found by their exports; the manifest's `"lanes"` field isn't read.

**Not built yet:**
- A Lua ring writer (needs a row in moy-spec).
- Lanes on the S3s (they wait on the core-0 spike).
- Policing of `moybyte.app`/`ui` natives called from a lane.

**Follow-ups now starting:**
- P4 two-rate audio (the owner's decision above).
- The Music system app (#110): Python, with http stations until P3.4 brings TLS.

### nikola-j — 2026-11-04

**WASI spike (P3 spike), Guition S3:**
- Image: libc-wasi costs +43,648 B. Headroom goes from 1,224,656 to 1,181,008 B, still 641 KB above the floor.
- Internal DRAM: +1,544 B, which the S3s' idle-desk margin of 170–270 B cannot take.
- The whole DRAM cost is WAMR's writable `native_symbols_libc_wasi` table, which WAMR sorts in place at registration. The WASI code is in flash.

**Verdict:** WASI commands stay out of P3.1's first cut.

**Queued after P3.1, owner OK 2026-11-04:**
- [ ] In the WAMR fork, sort the table at build time and make it const (flash). Re-vendor, and check the S3 idle guards.
- [ ] Then add WASI commands on the shell's PATH.

### nikola-j — 2026-11-05

**P3.1 progress (dfec4bce4):** the C shell runs on every console board: the board binding, the board's host table (ps/kill/log/mem/proc answer with the VM stopped), the ROLE door to the console, and the serial face's `sh` word. The Guition P4's app slots grew to 7.75 MiB for it (owner, 2026-11-05); its internal vfs is now 448 KiB. Pass: guition_p4 98/1/0, p4 108/1/0, guition_s3 90/1/0; the T-Deck passed 97/1/0 on the same shell code before the rebase. Still to do: step 4 (the Python servers behind the door, and the command programs on the PATH) and step 5 (the on-screen terminal).

### nikola-j — 2026-11-05

**P3.1 step 4 (8623a0744):** the shell's role commands are served from Python (`sh_roles.py`, imported on first use): perm, notify, service, lease, http, mic, lora, ble, usb, midi, media, snd, and `python` (-c or a REPL over stdin). `type: "command"` carts are programs on the PATH (`/bin`), run as their own scheduler row under their consent, with a 30 s guard. Pass: p4 108/1/0, guition_s3 90/1/0. **Carried into step 5:** role waits (http, mic read, lora recv, ble scan, snd play) block the VM thread for up to their cap, and Ctrl-C can't reach them; the on-screen terminal needs them interruptible. A background `&` command runs to completion before the door answers (the door is synchronous). Left: step 5, the on-screen terminal.

### nikola-j — 2026-11-05

**P3.1 done (ac73e772c):** the C shell's screen face. It is the Terminal system app: a VT100 grid in C (PSRAM, made on first open), with history and Tab completion; on the T-Deck the trackball moves the caret and walks the history, and a key row carries Tab plus the symbols its keyboard cannot type. Ctrl-C reaches the waiting role commands (http, mic read, lora recv, ble scan, snd play). Also in this landing: new windows open wholly on the glass (a cascade used to run up to 130 px past the 1024×600 desk); Music and Terminal take desk tiles; the on-glass suites remove the carts they push; browsershot relaunches a Chrome that stays silent. P3.1 covers #114–#121; next is P3.2, `pkg` and settings as files.

### nikola-j — 2026-11-05

**P3.2 done (59f737fba):** `pkg` and settings as files.
- **Settings:** `<store>/system/settings`, one `key = <JSON>` a line, strict per line. A legacy `system.json` reads as absent, so a board updated over this boots on its default settings once. The `settings` command does list, get, set, unset and reload. The web sync's system root carries the file.
- **`pkg`:** update, list, search, install [-y], remove, upgrade, sources, over the one installer, with Get Carts as its GUI face. It refuses a bad signature, a missing or cyclic `depends`, the chip, the engine's fit and THE SHARES' fit, store room, a permission the console lacks, and a command-name collision. Sources are `system/sources` (default moybyte-org/carts). The index signature is the OTA RSA scheme, as the document's last member (`tools/ota_sign.py sign-index`).
- **Open for the owner:** an unsigned index is read today, because moybyte-org/carts publishes no signature yet. Requiring it needs that repo's CI to sign.
- **Pass:** tdeck 98/1/0, p4 109/1/0. `pkg install teapot` took 7.7 s on the T-Deck (99 KB/s) and 1.2 s on the P4 (645 KB/s).

### nikola-j — 2026-11-05

**Owner, 2026-11-05: the shell's C/Python line.** The terminal is mostly C, so recovery works without Python and smaller boards can host it, with no duplication: an implementation moves down into C and Python calls it. No second copy is kept. Going into C with P3.3: the Terminal's screen face (grid, prompt, input; the Terminal app becomes a thin launcher, and the recovery console is the same component), the `system/settings` reader and writer, and cart remove and list over `native/moy_store`. Staying Python: `perm`, `notify`, `service`, `python`, command carts, and `pkg install/update/upgrade`. Already C: dash, the core utilities, ps/kill/log/mem, /proc, /dev, and the serial face. Device commands (http, mic, lora, ble, usb, midi, media, snd) wrap C drivers through Python today; moving them is optional and not scheduled.

### nikola-j — 2026-11-05

**For phase 5 (ELF device access), noted 2026-11-05:** the GPIO, UART and SPI lease table is C already (`native/moy_kernel/moy_lease.c`), and ELF takes those rows directly. Above it, two things are Python and must move into that C table before an ELF app can use the devices without the VM or around the arbitration: the Wi-Fi hold (`wifi_hold`/`wifi_release` tags, `runtime/shell/console_spine.py`) and the one-holder arbitration of mic, LoRa, BLE scan and media (`runtime/system/dev_*.py`, over C drivers). Plan: new lease kinds in `moy_lease` (wifi, mic, lora, ble, media), with the Python faces made thin over them. The shell's device commands (http, mic, lora, ble, media, snd) can then be served in C with no second copy.

### nikola-j — 2026-11-05

**P3.3 done (71cc4d5db): the recovery console.**
- **Entry:** three console crashes in a row (RTC-held count; a clean boot zeroes it; app, wallpaper and game crashes stay with the strike ledger) boot to the floor with reason "crashes". Any choice on the floor zeroes the count.
- **Screen:** the Terminal's C face (`moy_sh_face`, which the Terminal app also runs), drawn by `moy_sh_floor` through `moy_ui`'s RUN sink in the default seed theme's dark look, in petme128 (the theme faces live only in a frozen Python module). It shows the reason, the crash record, Try again / Safe start / Reboot, and the shell, with the card mounted from C. With no VM it serves the file commands, log, settings, `pkg list/remove` and reboot.
- **Input on the floor:** the T-Deck has keyboard, trackball and touch; the Waveshare P4 GT911 touch; the Guition S3 AXS touch; the Guition P4 GSL3680 touch (firmware uploaded on the floor).
- **Verified:** `kernel_gate <board> crashes` on all four boards (screen crc = host render, a command typed and run on screen, a tap on Try again back to the desk). Pass: tdeck 98/0, guition_s3 91/0, p4 109/0, guition_p4 99/0. 0 B of new internal .data/.bss; the floor's and a wasm run's state moved to PSRAM.
- **Open:** a touch-only floor can choose but cannot type letters until an on-screen keyboard exists (see the on-screen keyboard as future work).

Next: P3.4 TLS.

### nikola-j — 2026-11-05

**Recovery follow-ups (owner question, 2026-11-05), not scheduled:**
1. A keyboard already paired over Bluetooth reconnects on the recovery floor with no new UI: the floor brings up BLE and the C keyboard driver (`moy_input`), as it now brings up touch. The bonds are in the internal store, which the floor reaches.
2. A `bt` command in the C shell to scan for and pair a keyboard. Pairing moves from the Settings app's Python into C once, and Settings calls it (no second copy).
Measure BLE's internal-RAM cost on the S3 floors. Until then, touch-only floors choose by tap and take commands over serial; the on-screen keyboard is future work.

### nikola-j — 2026-11-05

**P3.4 done: TLS.** https verifies the server's certificate on every console, the S3s included: ESP-IDF's common CA bundle fits every floor. Only the signed updater keeps `VERIFY_NONE`, and a source guard holds it to that one branch.

**Flash** (bundle 17,924 B; image delta about 21–22 KB):
| board | headroom before | after | floor |
|---|---|---|---|
| T-Deck | 915 KB | 894 KB | 512 |
| Guition S3 | 981 KB | 960 KB | 512 |
| Waveshare P4 | 1396 KB | 1374 KB | 1024 |
| Guition P4 | 1115 KB | 1093 KB | 1024 (69 KB margin) |

**Handshake peak, desk and WiFi up** (mbedTLS state is in PSRAM via `CONFIG_MBEDTLS_EXTERNAL_MEM_ALLOC`):
| board | internal free before | internal peak | PSRAM peak, verified (VERIFY_NONE) |
|---|---|---|---|
| T-Deck | ~73.5 KB | 436–468 B | 13.8–21.3 KB (11.4–14.0) |
| Guition S3 | ~36.4 KB | 436–548 B | 13.9–19.8 KB (11.4–14.0) |
| Waveshare P4 | ~263 KB | 3.0–5.9 KB | 10.5–19.2 KB (6.8–11.2) |
| Guition P4 | ~176 KB | 2.1–4.4 KB | 10.5–16.3 KB (6.8–11.2) |

Verification costs no extra internal RAM and about 3–8 KB more PSRAM at the peak.

**On glass, all four boards:** `http get https://example.com/`, `pkg update` and `pkg install` + `remove` work; the updater check works; `expired.` and `self-signed.badssl.com` are refused. An https SomaFM stream plays on the T-Deck and the P4. Pass: 98/91/109/99, 0 failed.

**Clock:** no board sets its clock, so certificate time is the clock raised to the image's build day. An expired-before-build certificate is refused; one expiring after the build is accepted until something sets the clock. SNTP is the owner's call (it also changes the bar's clock).

### nikola-j — 2026-11-06

**P3.5 and P3.6 done (c3e03f3f7).**
- **asyncio** runs on the shell's one loop, a shell-owned `every` wake that exists only while a task lives (`runtime/system/aio.py`). Each task step runs as its process's callback: the guard, the overrun ladder and the task manager's CPU column. A process ends after its last task, and its end cancels its tasks. `sleep`, `sleep_ms` and socket streams are MicroPython's own. An idle asyncio service allocates nothing per frame (`test_frame_alloc`).
- **Restart policies:** `never` (the default), `on-crash` and `always`, back-off from 1 s doubling, capped at 3 ends in a row; 10 s of running heals the count. Set with `service policy NAME POLICY`, stored in `system/settings` (`service_restart`).
- **Verified:** `test_aio` (CPython plus desktop MicroPython under the real guard), `test_restart_policy`, and on glass an asyncio service beside the desk and an on-crash restart: T-Deck 100/0, P4 111/0.
- **Open:** asyncio for Player-run apps (the loop is installed by the first asyncio service), UART streams, the stream wait as an event wake, and a manifest-declared policy.

### nikola-j — 2026-11-06

**P3.7 done (7b1bfd35a): the Terminal's text apps.**
- **Shared support (C, `moy_sh_app`):** a command opens a full-screen or line app on its face. A full-screen app gets its own screen (the alternate screen, so the shell's grid comes back untouched), takes xterm keys, gets resize, and writes VT100. The serial face drives an app in caret notation.
- **`edit` (C, #117):** nano-like; ^S saves through `moy_fs_publish`, ^X exits and asks first if the text changed. It runs on the recovery floor with no VM.
- **`top` (C):** built on `ps`'s rows, which now carry the task manager's CPU and memory. `k` kills. It also runs on the floor.
- **`python`:** a line REPL in the console's VM; the floor answers "needs the console". Open: `input()` inside it hits end-of-input.
- **T-Deck:** the trackball gives the arrows; Mic opens the app's key row (Save/Exit/Kill/Quit plus the missing symbols).
- **Verified:** goldens at 320×240 and on the desk, floor renders, serial transcripts. Pass: tdeck 100/0, p4 111/0. `kernel_gate edit` changed and restored `system/settings` on both boards, from the desk Terminal and on the floor. No new C .data/.bss.

Next: P3.8, the mini-VM spike on the S3s.

### nikola-j — 2026-11-06

**P3.8 mini-VM spike: the numbers** (branch `minivm`, f4496588f, not landed; owner decides keep or drop).

**It works on both S3s.** When the VM stops for a big cart, a second MicroPython instance starts on the same task strictly after the full VM's teardown, with no `py/` change. Background services restart in it from `moy_stop` state, run through the cart, and return to the full console: every cycle passed (T-Deck 12, Guition S3 10; 128, 256 and 384 KB; an asyncio service and an `every()` service).

| | T-Deck | Guition S3 |
|---|---|---|
| Doom fps, dev | 55.4 | 38.7 |
| Doom fps, mini on (256 KB, every / asyncio) | 53.5 / 54.0 | 38.0 / 37.6 |
| mini tick per frame, avg (every / asyncio) | 0.69 / 0.85 ms | 0.78 / 1.0 ms |
| worst frame | 3.2 / 4.3 ms | 3.3 / 4.5 ms |
| mini boot to services started | 100–346 ms | 134–376 ms |
| heap floor, one service (every / asyncio) | 12.5 / 19 KB | same |
| internal SRAM | +16 B .bss, +112 B while running | +24 B .bss, +112 B |
| flash | +3.6 KB | +3.6 KB |
| service gap through a Doom run, dev | ~40 s | ~40 s |
| service gap with mini (in / out) | 4.2–4.9 / 4.8–6.6 s | 4.2–4.6 / 4.3–5.4 s |

**What it needed:**
- The root-pointer range is zeroed in two places.
- The GIL is released and retaken around `mp_init`.
- A guarded port patch stops the heap from growing into the cart's PSRAM.
- A frame-tail hook runs while the VM is down.

**What it does not do yet:**
- `/sd` is not mounted in the mini.
- Layer and glass services are unsupported.
- The on-glass zero-upcall test would need updating.
- The largest cost is the scheduler's own Python tick (~460 µs under Doom); a C-side 'next wake due' check would remove most of it.

**Worker's recommendation:** land behind the `mini_kb` knob, off by default (off costs no fps and +3.6 KB of flash), before turning it on.

### nikola-j — 2026-11-06

**Phase 3 gate** (dev 7b1bfd35, `board.py pass` × 4):
| board | first pass | after rerun |
|---|---|---|
| T-Deck | 99 passed, 1 failed (front_run brick siege lua, stop `place`) | flake (passes 3/3 alone) |
| Guition S3 | 91 passed, 2 failed (front_run brick siege lua "not drawing", stuck-run-vm-down) | 93/0 after a clean reboot; a rerun without one cascaded and needed `reboot` |
| P4 | 111/0 | — |
| Guition P4 | 100 passed, 1 failed (terminate-runaway timing) | 100/0 |

**Recurring:** a Lua cart started right after Sakura Lua quits sometimes finds the previous run still open or the route not HOME. Seen on both S3s; a fix worker is on it.

**Phase 4 SSH spike** (branch `ssh`, e5b4dcd9e, not landed): Dropbear 2026.94 with its own crypto (curve25519, ed25519, chacha20-poly1305; the image's mbedTLS lacks those). A real OpenSSH client signs in by password and runs `ls /` and `settings get` on T-Deck, Guition S3 and P4; exit status works; a wrong password is refused.
| | T-Deck | Guition S3 | P4 |
|---|---|---|---|
| image | +52.8 KB (872→821) | +52.6 KB (938→886) | +60.6 KB (1352→1292) |
| idle internal SRAM | −560 B | −596 B (**~150 B over the guard**; 292 B of algorithm lists can move to PSRAM) | — |
| internal SRAM, WiFi up + listening + 1 session | 79.9→78.0 KB | 42.7→40.8 KB | 270.5→267.4 KB |
| PSRAM per session | ~27 KB Dropbear + the 128 KB shell arena | same | same |
| `ssh host ls /` wall | 1.05–1.09 s | same | 0.55–0.67 s |
Before shipping: algorithm lists to PSRAM; a smaller session arena; C built-ins on the server task with only role commands hopping to the VM (today a long command stalls a frame). The Guition S3 with WiFi up (~42 KB internal free) is the constraint for a second TLS server.

### nikola-j — 2026-11-06

**P3.8 decided: the mini VM is dropped (owner, 2026-11-06).** "Python pauses" through an S3 VM stop stands (`processes.md` §5).

**Why:**
- It helps only Python background services, and the ones that matter during a game (media, the radio link) are C.
- Its price is 1–2 fps and 256 KB of the cart's PSRAM.
- It reaches neither the card nor the glass.
- In recovery it would be a convenience that could crash on the same Python.

**What outlives it, for a no-PSRAM board** (Cardputer-class): a MicroPython with only the services subset frozen boots in ~100–350 ms and runs one service in a 12–20 KB heap. The `minivm` branch (f4496588f) is kept. Its frozen subset and services-only boot are the reusable part; the swap machinery is not.

Phase 3 is complete.

### nikola-j — 2026-11-06

**P4.1 done (75d3c5300): SSH and mDNS.** Dropbear, with sign-in by password or `authorized_keys` key; `password_auth = no` refuses passwords. It serves only while a password is set (`passwd`), on `<name>.local`, with `edit` and `top` over the pty. Only door crossings hop to the VM.

**Built in:** T-Deck, Guition S3 and Waveshare P4. The Guition P4 denied it (996 KB against its 1024 KB floor); owner 2026-11-06: grow its slots so it gets SSH (follow-up running).

| | Guition S3 | T-Deck | Waveshare P4 |
|---|---|---|---|
| image | +61 KB (929→868) | →802 KB | →1277 KB |
| idle internal SRAM (always, built in) | 168 B | — | — |
| mDNS while serving | 5352 B internal (4 KB task stack) | ~5.7 KB with the socket | — |
| per session, internal / PSRAM | 1068 B / ~56 KB | 1104 B / ~56 KB | 1808 B / ~56 KB |

**Sign-in checks:** unauthenticated, wrong password and (with `password_auth = no`) any password are refused; the right password and an ssh-copy-id key are accepted, all by name. **Pass:** 100/93/111/101, 0 failed. Preflight green, combined with the clock.

**Owner 2026-11-06:** a console with no name set takes `moybyte-XXXX` from its MAC, so two consoles don't clash on `.local`.

**Follow-up running:** the Guition P4 slots, the default name, a `passwd` restart bug, and a measurement of mDNS's always-on .bss (~2 KB reported) on the S3s.

**Open:** a first-run password screen; SFTP is P4.4.

### nikola-j — 2026-11-06

**mDNS stays (owner, 2026-11-06).** The name (`ssh moybyte-XXXX.local`, later the web terminal and WebDAV) is worth its ~5.3 KB internal while serving. If the follow-up measurement confirms ~2 KB of always-on internal .bss on the S3s, the next step is to free it except while serving, not to drop mDNS. The owner decides from that measurement.

### nikola-j — 2026-11-06

**SSH follow-ups landed (145567a4f).**
- **Guition P4:** its slots grew from 7.75 to 7.875 MiB (the internal store shrinks to 192 KiB and was wiped). SSH and mDNS are built in; headroom 1108 KB.
- **Default name** `moybyte-XXXX`, from the chip's base MAC (the radio MAC on the S3s, the P4 chip's own on the P4s). It is never stored, since `name` syncs.
- **`passwd -d` then `passwd`** in one SSH session restarts the server (`moy_ssh_run.c`). Open: when `ssh` is the only radio holder, `passwd -d` drops the radio under its own session.
- **Pass:** 101/94/112/102, 0 failed.

**mDNS always-on cost, measured:** 1958 B of internal DRAM on both S3s (1910 B .bss, almost all function-static scratch: a 1460 B tx buffer, plus 263 + 65 + 65 B), and ~34.6 KB of flash. It comes with stock MicroPython's `network_wlan`, not P4.1; the 2026-10-01 T-Deck map already had it. Options:
- (a) the .bss to PSRAM via `SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY`: frees 1910 B, but IDF's fragments also move lwIP's and wpa's .bss (~7 KB total), so WiFi throughput needs measuring;
- (b) patch the component to allocate its buffers in PSRAM at init and free them at free: ~1853 B back except while serving, a ~30-line vendored patch;
- (c) turn off MicroPython's mDNS flags: flash only.

### nikola-j — 2026-11-06

**mDNS's internal .bss (owner, 2026-11-06: measure (a), keep it if no downsides).**
(a) `SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY` was **rejected**. IDF's fragments also move net80211's, pp's and libbt's .bss (20,672 B in all). The idle desk gains ~21 KB, but the WiFi driver's start then takes ~27.7 KB more internal and keeps it: WiFi-up internal free went 80,331→73,395 on the T-Deck and 43,155→36,087 on the Guition S3, into its DMA reserve. Throughput, TLS, SSH, the stream and ESP-NOW stalls were within spread.
(b) **landed:** mDNS's four buffers live in PSRAM while it runs (`tools/patch_mdns_psram.py`); .bss 1910→61 B. Internal free: T-Deck idle 125,515→127,371, WiFi up 80,331→82,187; Guition S3 idle 88,023→89,971, WiFi up 43,155→44,999. The S3 guards are re-baselined. `boards.md` now says not to turn (a) on.
Seen in passing: one of five 1 MB `cat`s over SSH on the dev Guition S3 returned 1,034,752 B.

### nikola-j — 2026-11-07

**P4.2 web terminal landed on dev (75f92e1e9), consoles only** (the Zero waits on its flash and gate decisions).

- **Board end.** The shell face is its own module, `native/moy_tty`. SSH and the web share it, one session at a time. The web side is `GET /term`: a pin-gated WebSocket behind the webhost's pin backoff.
- **Browser end.** On a board-served page the Terminal opens `remote`, which uses the same grid and face. The site's page (`build.sh --site`) runs `moy_sh` in the page on the browser's store, root `/moy`, with a 3 s budget per run.
- **Spike and decisions:** `docs/os_2026-11/web_terminal_spike.md`, and `system.md` §3.

Measured with `ws_probe`:

| | Guition S3 | Waveshare P4 |
|---|---|---|
| key → echo, median (p90) | 5.5–6.3 ms (6.5–11.6) | 4.5 ms (18.0) |
| connect → prompt | 64–152 ms | 74 ms |
| neofetch → prompt (2.2 KB) | 104–765 ms | 204–219 ms |
| Ctrl-C on sleep → prompt | 72–307 ms | 138 ms |
| top / edit first frame | 79–210 / 71–112 ms | 78 / 106 ms |

- The first key after about 0.3 s idle costs 88–90 ms because of WiFi modem-sleep power save; with power save off it is 6–10 ms.
- The board-baked bundle grew by 11.5 KB.
- The 4-board pass is green. Headroom: T-Deck 729 KB, Guition S3 796 KB, Waveshare P4 1202 KB, Guition P4 1048 KB.

Also on dev since 55e8b8b76:
- the pin backoff;
- SSH output gathered (the second neofetch stalled on the lwIP loopback's 8-pbuf queue);
- `/gpio` through leases;
- pkg and Get Carts downloads streamed;
- the shelf rescan re-reads only the changed folder (Guition P4 451→16 ms, T-Deck 1232→37 ms);
- the Python match tick allocates nothing, so Brick Siege matches run at 30.00/29.88 ticks/s against 29.25/29.40 before.

### nikola-j — 2026-11-07

Landed on dev 671aabf1c (CI green: CI, Web console E2E, Firmware build, Pages): the web console's pin is replaced by pairing (single-use QR token or the console password over SPAKE2) and a per-browser device key with sealed (AES-GCM) requests, answers and /term frames; revocation in Settings → Paired browsers and `passwd -l` / `passwd -r`. An adversarial review's findings were fixed before landing (hello-flood un-pairing, global lockout hitting paired keys, guess-rate decay, 8-character password minimum, 64-bit expiry clock, sign-out on password change, page downgrade switches). Every sign-in and sync stamp is Unix seconds via `moy_net_time()`. Every board's `headroom_floor_kib` is 0 (owner, 2026-11-07). Verified on the Waveshare P4: QR pair, key reload, password pair, `passwd -r all`. Before that, 3a5887e79 fixed the board-served Terminal not drawing state messages until the next key (the red Web console E2E since 75f92e1e9).

### nikola-j — 2026-11-07

Phase 5 steps 1 and 2 landed on dev f7890030e (CI green):
- **P5.1:** a Lua app holds its roles, and its `io`/`os` reach only its granted files.
- **P5.2:** each Lua or wasm run holds its own grant (`moy_app_run_t`), and a Lua app's file left open is saved at exit.

The phase-5 `elf_loader` spike on the S3 was a GO (numbers on #227). The Lua binding keeps no internal RAM of its own: the Guition S3's idle desk has 8 bytes of slack against the wasm idle guard. Step 3 (process tables and lease kinds) is in progress.

### nikola-j — 2026-11-07

**Phase 5 step 3, batch 1 on dev (549550964).**
- **Lua engine:** holds several runs, each a row with its own VM, console, media and p8 machine (bdce710dc).
- **Player:** the kernel's Player plays several runs, so Lua games join the running set beside Python ones (d57cda3b5).
- **Crash record:** names the game's process by pid (3d02d3631).
- **Run rows:** a live run's row is internal SRAM; the idle row is PSRAM (327b6ae07).
- **Process table:** `moy_proc`, the kernel's table across tiers (1639c3184, c38ecd732).
- **Compiled carts:** several wasm sessions at once, each with its own pools (a9f6c2e76).
- **Host:** the buffer sweep survives a collection during its copy (549550964).

**Checks:**
- Preflight green.
- Four-board pass: T-Deck 103, Waveshare P4 112, Guition P4 104 and Guition S3 95 passed, no failures except one on the Guition S3. That was `test_a_lua_run_in_front_folds_to_the_glass` (0 folds), the known order-dependent failure; it passes when the Lua tests run alone (10/10).

**Next for step 3:** device leases (mic, LoRa, BLE, media) are in a worker's branch; services on P4 core 0 come after.

### nikola-j — 2026-11-08

**Batch 4 on dev (184d8796f).** Phase 5 step 3:
- **Device ownership is now kernel leases.** The mic, LoRa, BLE central and media players are lease kinds in `moy_lease`; a driver's open takes the lease and its close lets it go (fe2d7a632).
- **The shell's device commands are served in C over those leases:** `mic` (fe2d7a632), `lora` (f5034f023), `ble scan` (f6c72f5e8).

The T-Deck check passed: each device is refused to the shell while a Python app holds it, and the `lease` listing names the holder. LoRa receive is unchecked on glass, because no other node was on the air.

Also in this batch, P4 console-overhead fixes: blocking PPA/snapshot fences, the scale started before the snapshot, and no canvas reset for compiled runs (#158).

Preflight green. Board pass: T-Deck 103, Guition S3 96, Waveshare P4 112, Guition P4 104 passed, 0 failed.

Left in step 3:
- the WiFi hold as a lease kind;
- `media` served in C;
- services on P4 core 0.

### nikola-j — 2026-11-08

**Batch 7 on dev (e0bf3bab6).** Phase 5 steps 3 and 5 and the Lua half of the tier-conformance test:
- **Compiled games in the kernel's C front with the VM up** (da511ff61, abb9be3b4, a1b84c68b). Jet Teapot goes 28 → 33 fps on the Waveshare P4, and Doom 48 → 54 (numbers on #158).
- **WASI preview1 commands** (ba1eadd04, 51df9ac6e, e0bf3bab6). A wasi-sdk `cat` and a Rust `wasm32-wasip1` hello run unchanged in the shell on every board, through our own adapter over the shell's C, not WAMR's libc-wasi. The image cost is about 19 KB on the S3s and 25 KB on the P4s. `wait` now reads a background command's exit code (db5246a85).
- **The WiFi hold is a row of the lease table** (a9aa74bbe).
- **Lua services run in a state of their own,** on their own task on a P4's core 0 (6b37fd6c6). On glass they survive an app switch, Stop works from the task manager, and the heap row is exact. The S3s refuse them.
- **Tier conformance:** the achievements process runs as a Lua service, and `tests/test_achievements_proc.py` runs the same bodies on Python and Lua (bf803eb73). Wasm is an xfail until there is a compiled-service ABI.

Preflight green. Board pass: T-Deck 106, Waveshare P4 114, Guition S3 99, Guition P4 106 passed, 0 failed.

**Open owner calls:**
1. The compiled-service ABI: timer callbacks as exports the OS calls, or WASI's `poll_oneoff`.
2. Whether music file playback moves into C, so the shell's `media` and the Python face share one path.
3. Whether services get role names (files, prefs). Python services don't today.

**Next:** step 4, the ELF tier. Part 1 (loader, ordinal source, SDK, commands) is built on the host and going on glass now.

### nikola-j — 2026-11-08

**Batch 8 on dev (5e4e4f8c6).**
- **Phase 5 step 4, the native ELF tier, part 1** (8dec4bfe8, 4e9e94f82, 2326f84ac):
  - Espressif's elf_loader 2.1.0 is vendored and patched under `native/moy_elf`.
  - **The ordinal source** `native/moy_elf/os_table.json` (41 rows) generates the kernel's table and the SDK's header and stubs, and a newer-table module is refused.
  - **Native C commands run in the shell** as jobs the door steps: hello, cat through pipes, files under the app's grants, threads and mutexes, Ctrl-C 130, budget 137, the sweep. The install prompt reads "Full access to the console".
  - **SDK:** `tools/elf_cart.py` builds and signs per chip.
  - **On glass:** in all four suites. A load stalls the frame ~25 ms on the T-Deck and ~17 ms on the Waveshare, most of it the signature check, and uses no internal SRAM.
  - **Image cost:** ~28–30 KB flash, `.dram0.bss` +141 B.
- **Phase 6 step 1, intents and MIME types** (ba390fd21): the MIME table, the `handles` field, `open_with`/`share`, the "open with" menu (goldens on 22 configs), and the receiver's grant.
- **Test fixes:** the terminal test's line wait (78a209c5f, CI's flake), and the soft-reset PSRAM check (5e4e4f8c6: a growing largest block is not a leak).

Preflight green. Board pass: T-Deck 107, Waveshare P4 115, Guition S3 99+1 (the PSRAM check, fixed and re-run green), Guition P4 107.

**ELF still open:** sockets/`nc`, the Player for native apps, P4 U-mode isolation (planned), core dumps, a PIC libc sysroot, lane exports.

**New owner call:** `open_with` needs no permission, so a background service can bring an app to the front.

### nikola-j — 2026-11-08

**On dev: phase 5 WASI jobs and phase 6 steps 1–2.**

- **ea6720d71, WASI commands are stepped jobs.** A foreground WASI command is now a job the shell's door steps, like a native one, so a long command keeps the console drawing and Ctrl-C reaches it. One step loop (`moy_sh_prog_step`) serves both tiers.
- **bd4d890a9 and f5a4b0d1b, the files model (phase 6 step 2):**
  - The shared folders go by their names: `files/Documents`, `Pictures`, `Music`, `Recordings` and `Downloads`.
  - A compiled cart's files live in `apps/<id>/`.
  - New permissions: `files:<folder>`.
  - `moybyte.pick` and its picker, and Files' "Open with…".
  - The sync RPC's fourth root, `apps/`. Every file crosses as bytes, with one writer per mode: the browser keeper in site mode, and the board in board mode.
  - No migration: an old `files/<kind>/` reads as absent.

Preflight is green on both batches, and each board pass is clean: T-Deck 107, Waveshare P4 115, Guition S3 100, Guition P4 107.

**In preflight now, as one batch:** clock and alarms (phase 6 step 3: `moybyte.at` under `alarms`, `cron` and `at` in the shell) and connectivity events (step 4: `net`/`ble` messages to Python and Lua).

**Left in phase 6:** step 5, USB mass storage.

### nikola-j — 2026-11-08

**Batch 11 on dev (c287cf1dc), phase 6 steps 3–4.**
- **Clock and alarms** (87cfe67fb):
  - `moybyte.at(t, fn)` under the new `alarms` permission. An alarm lights the screen from the idle ladder.
  - `cron` (`/etc/crontab`, five fields plus the `@` shortcuts, in the console's zone, armed while the clock is synced) and `at`. Their jobs run as faceless shell sessions (`moy_sh.Job`), with output in the OS log.
  - Real light sleep with an RTC wake is still #130; "sleep" is BLANK.
- **Connectivity events** (step 4): WiFi and BLE up and down are posted on the input table's `radio` ring. One router wake delivers them as the `net` and `ble` messages (`fn(up, why)`) to Python wakes and the Lua service mailbox.

Preflight green. Board pass: T-Deck 108, Waveshare P4 116, Guition S3 101, Guition P4 108 passed, 0 failed. The alarm test (an `at` job and a waking alarm through `power off`) runs in all four suites.

**Step 5 (USB mass storage)** is on the T-Deck now. The Waveshare's high-speed OTG port isn't cabled to the bench host, so its half is host-tested only.

### nikola-j — 2026-11-08

**Phase 6 step 5, USB mass storage, on dev (2822b83eb).**
- **The mode:** Settings → General → USB drive. It is a mode switch, not a combined serial+drive device.
  - **On the T-Deck,** the S3's one USB port goes from USB-Serial/JTAG to the drive (`303a:4008`). Card transfers wait for the panel flush's band gaps.
  - **On the Waveshare,** the drive uses the high-speed OTG port, and the CH343 dev channel stays.
- **The store:** held closed (`moy_store.card_hold`) while the computer has the card. Every `/sd` path answers EBUSY.
- **Getting the port back without hands:**
  - It returns 30 s after no computer configures the drive, or 10 s after an unclaimed eject.
  - A restart switches the PHY back first (the esp-idf#9826 trap).
  - On glass the dev channel came back 1.1 s after the host powered the drive off.
- **Checks:** preflight green. Board pass: T-Deck 108, Waveshare P4 116, Guition S3 101, Guition P4 108, 0 failed. T-Deck internal RAM +752 B `.dram0.bss`, which is TinyUSB's fixed state.
- **Not verified:**
  - the Waveshare's drive, because its OTG port isn't cabled to the bench host;
  - the Guition P4 and Guition S3, which deny the driver (reasons in their board.toml).

**Phase 6 is built.** What's left of the sprint is phase 5 step 4's remainder (ELF part 2 is in progress: a module libc, sockets, `nc`) and the owner calls listed above.

### nikola-j — 2026-11-08

**Phase 5 step 4, ELF part 2, on dev (bf3142ac7).**
- **The SDK's own small C library** (`sdk/libc/`): stdio, printf (bit-exact with glibc), scanf, strtol and strtod, getopt, a heap over `mmap`. A module takes only stateless pieces from the toolchain's libc, and the RISC-V libgcc helpers that aren't position-independent are replaced.
- **Sockets:** 21 rows appended to the ordinal source (version 62): mmap, BSD sockets, getaddrinfo, poll/select/fcntl.
  - They work under the `network` permission, and each socket is a handle swept at the process's end.
  - Blocking calls wait in slices, so Ctrl-C and the budget reach them.
  - The first socket holds WiFi under a new `native` lease tag.
- **Unmodified `nc` and `head`,** built with the SDK, run on the T-Deck and the Waveshare P4. On glass, nc dials this host and listens for it. The CMake toolchain files give byte-identical modules.
- **A loader patch** skips NONE relocations (patch 5).

Preflight is green; the browser lane is green on its rerun. The first run hit a flake in `test_web_sync_e2e`'s `sync_apps` scenario, which is being investigated. Board pass: T-Deck 108, Waveshare P4 116, Guition S3 101, Guition P4 108, 0 failed. Image cost ~9–10 KB flash, `.dram0.bss` +16 B.

**Gaps:**
- libm doesn't link into a P4 module.
- Services can't open sockets.
- The Player for native apps, core dumps and lane exports are deferred.
- P4 U-mode isolation is in progress.

### nikola-j — 2026-11-08

**Owner decisions, 2026-11-08** (to be written into the area docs by the steps that build them):

1. **One service model on every tier:**
   - A service is a program blocking in one kernel wait on its own event queue (timers, messages, `net`/`ble`, descriptors).
   - Each language's style is a library over it: Python asyncio, Lua `every`/`on`, WASI `poll_oneoff` over an event descriptor, ELF `poll`.
   - It absorbs one supervisor (budgets and strikes) and one queue for calls into the VM task.
2. **Music file playback moves into C:** one path for the app and the shell's `media`, as its own step with an audio check on glass.
3. **Services hold their app's storage** (built, batch 14). Concurrent edits are the app's job; the app talks to its service by messages.
4. **One `front` permission gates every way to take the screen** (built, batch 14). A background request without it becomes a notification.
5. **One source for the OS call surface:**
   - It covers Moybyte's app and OS calls only; moy-spec's game verbs stay moy-spec's, and WASI keeps its names.
   - It generates the ELF ordinals, the `moybyte.app` imports, the Lua names, the Python check and the docs table.
   - It is done before the service model, while there are no users and the ABI can still be reshaped.
6. **Python runs become run objects:** one `ws.run` reference instead of swapping about 12 fields, landed in one change. Speed is measured on the S3s before it lands.
7. **Messages are one mechanism:**
   - `moybyte.send(app_id, name, *args)` and `moybyte.on(name, fn)` with the sender, on the process's event queue.
   - Within the same app, always allowed. Across apps, only if the receiver's manifest lists the name under `receives`. The system (pid 1) always.
   - OS events are messages from the system.
   - `moybyte.tell` goes away.
8. **Achievements are per game:**
   - The manifest declares `"achievements": [{id, title, icon, hint, goal?, secret?}]`.
   - A game unlocks with `send("moybyte.achievements", "award"|"progress", ...)`, wrapped by `moybyte.award`.
   - The OS stamps the sender, so a game can only unlock its own.
   - The console's badges become the shell's own list.
   - The store moves to prefs (no migration; dev boards re-seed).
   - `achieve(kind, key)` goes away.

**Order:** the small review fixes, then the call-surface unification, then the service model (with messages and achievements), then the run object, then music in C, then the medium review items (generated permission table, built-in identity by origin, WiFi holders per process).

### nikola-j — 2026-11-08

Landed on dev (b21f78c06), preflight green, four-board pass green:
- **Services hold their app's storage** (decision 3): a service gets its own grant, owned by its pid.
- **The `front` permission** (decision 4) is the one gate for taking the screen; a background request without it becomes a notification.
- **One source for the OS call surface** (decision 5): `native/os_calls.json`, generated by `tools/gen_os_table.py` into the ELF table, SDK, app ABI, wasm, Lua, Python and docs. Each permission's tiers are now derived from the rows that serve it, so a prompt never lists what the tier cannot do (a Lua cart asking for `network` no longer gets the Wi-Fi line). The ELF table adds rows 62–79.
- **`native` → `full_access`.**
- **The review's elegance fixes:**
  - one folder rule for apps and commands;
  - one admission for compiled modules (Unknown sources retired);
  - the exit statuses are defined once in `moy_proc_exit.h`;
  - the docs say what is enforced.
- **The web E2E flake** fixed: a lock in net_binding.

Next: the service model (decisions 1 and 7, built host-side, awaiting a rebase and a pass), then the WASI/ELF faces of the wait, and per-game achievements once three product questions are answered.

### nikola-j — 2026-11-08

Landed on dev (54d975c65). Preflight is green and the four-board pass is green.
- **One service model (decisions 1 and 7):**
  - Every process has one kernel event queue (`moy_evq`) and blocks in one wait, under one supervisor (`moy_super`: 20 ms slice, 300 ms abort, 3 strikes, then suspended), with one queue into the VM (`moy_vmq`).
  - Python handlers are `fn(sender, *args)`.
  - `moybyte.send(app, name, *args)` replaces `tell`. The rule: same app always, another app only by a name in the receiver's `receives`, the system always.
  - WASI and ELF block in `poll`/`poll_oneoff` on event descriptor 31, and have `moy_send`/`moy_on` (rows 80/81). ELF rows 38–40 (the timer and event hooks) are retired.
- **P4 U-mode isolation:** native modules run in RISC-V U-mode, confined by PMP to their own memory. Numbers are on #227.
- **Fixes:**
  - a native command's app-ABI grant leaked once per run;
  - a VM stop or soft reset left its processes' event queues behind (340 bytes of PSRAM each time).

Next, already in preflight: the run object (decision 6), measured on both S3s as no slower (T-Deck: Star Catcher 62→62, Brick Siege 47→49, Coin Quest 60.5→61 uncapped), and ELF services run by the scheduler. Then WASI services. Per-game achievements wait on three product questions.

### nikola-j — 2026-11-08

Per-game achievements, owner answers (2026-11-08):
- **The game tracks its own progress.**
  - `award(id)` unlocks a badge.
  - `progress(id, value)` reports the game's current value; the OS stores the last value, draws the bar and unlocks at the manifest's `goal`.
  - Distinct sets, running totals, bests and streaks are the game's own logic, and the shell tracks its own milestones the same way.
- **A deleted game's badges** stay in prefs and stay listed under the game's name.
- **The unlock banner** names the game ("Star Catcher: badge found!").

### nikola-j — 2026-11-08

Owner, 2026-11-08, on the S3s' "user services in Lua and wasm are P4-only" line (`docs/os_2026-11.md` §5): "I wouldn't disallow it explicitly, unless it's a very bad experience."

Next: measure a Lua service and a WASI service on both S3s:
- the internal SRAM and PSRAM one costs;
- a game's fps with a service idle and with one waking every 100 ms;
- a start while a game holds most of PSRAM.

The numbers come back here for the call.

### nikola-j — 2026-11-08

Landed on dev (f25b5b180). Preflight is green. In the four-board pass, the T-Deck, the Guition S3 and the Guition P4 were fully green. The Waveshare P4 failed one test, `test_elf_commands_run_in_the_shell` (the libc probe's redirected output read back empty), and passed it twice when re-run alone. I'm watching it as a possible write/close race.
- **Python runs are run objects (decision 6):** `ws.run`, a `procs.Run`, replaces the World swap. A guard test (`tests/test_run_object.py`) fails any Workstation reach into a run's fields. Measured uncapped with the diag on, it is no slower:
  - T-Deck: Star Catcher 62→62, Brick Siege 47→49, Coin Quest 60.5→61;
  - Guition S3: 51→50/52, 42→42, 52→55, with identical per-phase ms.
- **ELF services are the scheduler's:**
  - they are started, listed, stopped and restarted like any service;
  - their app calls hop to the VM's task;
  - a wake that never polls again is struck once per 300 ms and killed with 137.
- **WASI services:** each runs on its own task with no session, and a wake past its strikes is terminated with 137. They are P4-only for now, pending the S3 measurement.
- **The terminal test's CI flake fixed:** it read its log by seeking a file offset it shared with the child process.

Running now: the S3 measurement of Lua and WASI services, and per-game achievements (Harpoon Pop as the example game).

### nikola-j — 2026-11-08

moy-spec direction (owner, 2026-11-08):
- **Apps stay Moybyte's.** Permissions, services, files, consent, messages and the app guide (`docs/app_api_v1.md`) never go into moy-spec, which stays a games-only spec.
- **Scope frozen.** moy-spec changes only when a Moybyte game needs a verb. No adoption push for now.
- **The repo question is decided by friction.** If vendoring libmoy, audio and the PICO-8 shim keeps costing, fold moy-spec's sources back into this repo as a directory, with the verb table, conformance and docs still publishable from there.
- **The SDK splits the same way.** The game half (templates, CLI, conformance) stays moy-spec's; the app half (permissions, services, stubs from `native/os_calls.json`) is Moybyte's own tool. The SDK goes on the plan after tier parity and the app/service `entries` field.

moy-spec's `main` last changed 2026-10-22 (SPEC.md 8.1, an optional sfx name). Since the September PICO-8 work it has had refinements and cleanups only, no new verbs.

### nikola-j — 2026-11-08

SDK shape (owner agreed, 2026-11-08):
- **One `moy` for the user.** moy-spec's `moy` gains a git-style hook: an unknown subcommand `moy <x>` runs an installed `moy-<x>`. It is a tooling hook, not a spec change.
- **Moybyte ships `moy-app`,** generated from `native/os_calls.json` and the app guide's templates: `moy app new` (by tier and type), `moy app check` (the manifest's `moybyte` block, with the console's strict reader), `moy app stubs` (Python stubs and Lua annotations) and `moy app push`.
- **`moy check`** also checks the `moybyte` block when `moy-app` is installed. A game dev installs only moy-spec.

It comes after tier parity and the app/service `entries` field.

### nikola-j — 2026-11-08

## Lua and WASI user services on the S3s: measured

Branch s3svc, commit 467b5d83a (not landed). It enables both on the T-Deck and the Guition S3.
- **Lua:** a core-1 task at priority 2, with a 12 KiB stack in PSRAM.
- **WASI:** a session on core 1.
- **Also fixed:** an input-reader leak per VM stop. With services running, 8 stops exhausted the readers and every game ran at 5 fps.

Pass: tdeck 109/1/0, guition_s3 102/2/0. Image headroom: tdeck 460 → 451 KB, guition_s3 544 → 534 KB.

### Memory per service, idle desk (median of 5, bytes)
| T-Deck | PSRAM free | SRAM free / largest |
|---|---|---|
| no service | 5,217,844 | 126,315 / 86,016 |
| Lua running | −38,040 | −356 / = |
| WASI running | −479,876 (largest −524,288) | −1,164 / −4,096 |
| both | −517,900 | −1,520 |
| after stop | back to baseline | WASI leaves −268 held, largest −4,096, for the rest of the boot |

| Guition S3 | PSRAM free | SRAM free / largest |
|---|---|---|
| no service | 4,709,504 | 89,583 / 49,152 |
| Lua running | −38,084 | −356 / = |
| WASI running | −479,872 | −1,164 / −2,048 |
| both | −517,944 | −1,520 |
| after stop | baseline | WASI leaves −268, largest −2,048 |

Three more start/stop cycles of each service on the T-Deck gave identical figures: no leak per cycle.

### Game fps, uncapped with diag on (median of 5 runs)
"Idle" means the service is running with nothing waking it; the WASI fixture wakes itself every 20 ms. "Pinger" is a Python service that wakes the service every 100 ms.

| T-Deck | Star Catcher | Brick Siege |
|---|---|---|
| no service | 62.0 | 49.0 |
| pinger alone | 62.0 | 48.5 |
| Lua idle | 61.0 | 45.5 |
| Lua + pinger | 60.0 | 45.0 |
| WASI idle | 59.0 | 45.0 |
| WASI + pinger | 59.0 | 44.0 |
| no service again | 62.0 | 49.5 |

| Guition S3 | Star Catcher | Brick Siege |
|---|---|---|
| no service | 50.0 | 42.0 |
| pinger alone | 52.5 | 42.0 |
| Lua idle | 52.0 | 41.5 |
| Lua + pinger | 51.0 | 41.0 |
| WASI idle | 50.0 | 41.0 |
| WASI + pinger | 50.5 | 40.5 |
| no service again | 51.0 | 41.0 |

The T-Deck's Brick Siege drop with an idle Lua service (49.0 → 45.5) likely comes from the scheduler's 20 ms poll, which runs while any Lua or compiled service lives; a Lua service with no timers shows it too.

### Pressure
A third WASI service started beside Doom (2–3 MiB zone) was refused cleanly with "out of memory … allocate linear memory failed", exit 1. Lua starts at about 5–10 KB of free PSRAM failed cleanly (ENOMEM, or "no source"). There was no crash or reboot, and Doom kept drawing. Everything recovered when the memory hog stopped.

### When a compiled game stops the VM
Guition S3: 10 Doom cycles, T-Deck: 9. Each service got its TERM, ended within milliseconds and came back after the stop. Rows were reused, input readers stayed at 6 free, and PSRAM stayed flat. The T-Deck's internal SRAM dropped 11.5 KB after the first cycle, then held flat.

### Found on dev, not caused by services
On the T-Deck, a compiled game's load refused after the VM has already stopped leaves the VM down until a reboot. The first kernel `sh` command of a boot holds 161,656 B of PSRAM through the stop, which splits the block Doom Z4 needs.

### nikola-j — 2026-11-08

Landed on dev (b1044f451). Preflight green; four-board pass fully green (tdeck 108, p4 117, guition_s3 101, guition_p4 109; no failures).

- **Per-game achievements (decision 8):**
  - manifests declare badges; games unlock with `moybyte.award` / `moybyte.progress` and can unlock only their own;
  - the shell's badges are the `system` sender's;
  - badges are stored in prefs; a deleted game's badges stay listed;
  - the banner names the game; Settings lists badges by game;
  - Harpoon Pop declares four badges; Lua games can award too;
  - one achievements process per VM.
- **Browser re-seed:** a returning browser now replaces a system cart whose bundled version is newer, as boards do. This fixes the owner's Notes NameError (a stored Notes asked for the old `files:docs`) and the achievements crash (a stored v1 handler). A `files:<folder>` naming no folder now refuses the launch by name.
- **`docs/app_api_v1.md` is the app author's guide,** with its example apps run by the suite.
- **Music's lists drag and fling:** the ui host reads the held pointer itself; Music and Calc had dropped it.
- **U-mode lazy-FPU fix:** an interrupt in the trap window made a retried FPU instruction look illegal and killed the module (5/50 → 0/50 on the Waveshare).
- **Lua app parity:** a Lua app holds the same `moybyte` table as a Lua service: `on`/`every`/`after`/`at`/`cancel`, notify, open_with/share/pick, `log`, clipboard and theme reads.
- **Fixed:** a VM's return start ends every run grant the stopped VM's processes held, so no grant is left per VM stop.

### nikola-j — 2026-11-08

Owner, 2026-11-08:
1. **Lua and WASI user services run on the S3s.** They land with two follow-ups: no scheduler poll while every service sleeps, and a WASI service's memory counted in the S3 memory budgets.
2. **A Python user app gets `clipboard` under the `clipboard` permission,** as wasm, ELF and Lua apps do (landed in b1044f451).

### nikola-j — 2026-11-08

Owner decision (2026-11-08): flood safety for service messages, all three parts:
1. Each sender has a bounded queue at each receiver. Past the cap, send answers FULL and nothing is queued.
2. Dispatch is bounded and fair: a service is handed a bounded batch per step, round-robin across senders, so a flood cannot sum into a slice overrun.
3. award/progress coalesce in the game's own process (the SetStat/StoreStats model): an already-found badge sends nothing; progress sends its newest value at most every interval, at once on reaching the goal, and at exit. Authors may call them freely.

### nikola-j — 2026-11-08

Queued (owner 2026-11-08, not urgent unless something depends on it): WASI commands in the browser's Terminal. The site's shell runs the C built-ins only; a WASI adapter over the browser's own WebAssembly engine would run a wasi-sdk command there as on a board. ELF stays board-only.

Also found: the dev site published the boards' bundle (no shell) because a workflow_run Pages deploy runs master's pages.yml, whose dev step lacks --site. Fix c78ab6a99 (site/build.py builds dist_site itself under CI) rides the next push.

### nikola-j — 2026-11-08

Queued at the end (owner 2026-11-08): the browser console keeps decisions in Python/C and its JavaScript does only I/O. Audit moy_store.mjs, worker.js and web_boot.py for rules that have a Python or C twin (system-cart seeding vs moy_seed.py, the skip lists, cart/theme naming, zip writing); move them into the VM, seeding first, keeping the mode-before-seed boot rule; add a ratchet test pinning the JS store's exports so they can only shrink.

### nikola-j — 2026-11-08

Owner decision (2026-11-09): harden the ELF tier's isolation on the P4s, right after the U-mode panic fix lands ("no point in calling it secure if it crashes"):
1. A per-call argument sweep generated from os_calls.json: every pointer argument as NULL, a kernel address, another process's buffer and a buffer straddling the module's end; every handle as stale, foreign and reused.
2. Stack-pivot cases: sp into kernel stack, PSRAM and another thread's stack, then a trap, a call and an interrupt.
3. A teardown soak, looped: a kill while threads are inside calls on both cores, an exit mid-call, a thread exit during a reap, a pid/handle reused right after a reap.
4. M-mode stack and heap canaries and a heap-poison check after every attack.
Each must end the attacker alone, with a fault record, the console's frames going on.

### nikola-j — 2026-11-08

Owner decision (2026-11-09): `moy-app check` infers the permissions a module needs from its imports (wasm) or ordinals (ELF), from os_calls.json, and warns about a permission used but not declared. Part of the SDK item.

### nikola-j — 2026-11-08

Owner (2026-11-09), after reading KoaOS: queue a threat-model section with the app API guide, and crypto/RNG rows for apps on every tier. Capstone: a mesh messaging app on the T-Deck, Meshtastic or Reticulum (the choice is open).

### nikola-j — 2026-11-09

Pushed to dev 784e69079 (preflight green): e0f7ddfd3 the site builds its own Terminal-shell bundle under CI (a workflow_run Pages deploy runs master's pages.yml, which built dev without --site); 784e69079 radio stations are fetched with no Referer (SomaFM answers 403 to a github.io/localhost Referer) and Swiss Jazz's address no longer redirects https to http.

### nikola-j — 2026-11-09

Landed on dev f3dfa3f2e (8a55a9597..f3dfa3f2e), preflight green; four-board pass green on the stack before its last three commits (T-Deck 109, Waveshare P4 118, Guition S3 102, Guition P4 110, none failed):

- **S3 services**: Lua and WASI services run on the S3s (5ca20087d); nothing polls services while they sleep (f29a0907f: T-Deck Brick Siege with an idle Lua service 47 → 49 fps, same-image A/B); a service's PSRAM counts in the PROCS share, so a game's launch offers to close services it doesn't fit beside (a4fbfc1a3).
- **Compiled-tier parity** (739ce32a6) and **gaps** (c98c432a0, 00a133c2d, 17d016110, 88d746aac): wasm apps get messages, notify, open_with/share/pick, award/progress, at, every/after/cancel, log, files duplicate/rename/new_name, and the net/ble events; WASI gets notify, award/progress, log, timers, at, prefs, clipboard, open_with; ELF ordinals 82–90 (award, progress, every, after, cancel, at, files rows). Table version 91. Still missing: ELF `pick`, compiled `status` (awaiting the owner's call on the design), compiled leases and device APIs.
- **Flood safety** (d2cc7adb3): per-sender queue cap answering FULL, turns and bounded batches per step, award/progress coalesced at the call site; **one achievements message is cheap** (548f9112b: a repeat does no I/O).
- **The U-mode panic** (238d290af): `moy_u_enter` stored the uctx below sp with interrupts on; an interrupt in that window overwrote it. Latent since a3e255c43; fixed by lowering sp first.
- **A reused pid hears its timers** (3bad1a2c2): `moy_evq_hears` replaces a Python memo that outlived its queue.
- **The threat model** (da2d8611b): docs/os_2026-11.md §4, README pointer; app_api_v1.md gets a start-here table per tier.
- Test isolation: f3dfa3f2e, efd1008c7, 0f379f4c1.

### nikola-j — 2026-11-09

**Batch 3 on dev (5d298d8c6..4e8bc8852).**
- Crypto and RNG rows on every tier (65076d1f9).
- Music file playback in the media service's C, for Music, the shell's media and the browser (824754dd3, dd35015e1, 0211ec33f, 4f66afb3e, 97cd53384).
- ELF isolation hardening on the P4s (90da6e6d9), and the P4 suites that attack it (384ba4f87).
- The `entries` field: an app and its service are one cart, with start/stop calls, install prompt, autostart and signed per-chip builds (f3f66de88, 295ab02f2, 633064f52, 38429a14b, f455b6b3d, 1d3b75f46).
- A WASI program reads a console call's door code as errno (5641d0cb8).
- A copy keeps its scripts' load order (006f4f420).
- Fixes the board pass and preflight found: the S3s' text bound (41fd5a279), the sh_roles map (b7d7f4f19), a native-service test race (4e8bc8852).

Preflight is green. Board pass: Waveshare P4 118, Guition P4 110, T-Deck 109, Guition S3 102, 0 failed.

### nikola-j — 2026-11-09

**Owner decisions, 2026-11-09, from the threat-model review** (doc: docs/os_2026-11/threat_model.md, landing):
- A cart that arrived as files (card, SFTP, USB, a paired browser) has no consent record. It is asked for its permissions on its first run, like an installed cart. The P4's `full_access` prompt line says that an unsigned module runs unconfined.
- An app id names a cart only in its own folder (the rule built-ins got in eb57f46a8). A hand-copied cart cannot take an installed app's id, prefs or consent record.
- `http` may reach the LAN: the prompt is reworded to say so, with no address filter.
- A compiled program's media handle plays files only from its own folder and the folders its `files` permission names. Anything else is DENIED, existing or not.

### nikola-j — 2026-11-09

**Owner decision, 2026-11-09:** a Bluetooth keyboard must be picked in Settings. The console no longer connects to the first HID keyboard it hears. (The encrypted-link half is on branch `hardening`, 68d9d7690.)

### nikola-j — 2026-11-09

**Owner decisions, 2026-11-09:**
- Ed25519: vendor Monocypher as a pinned copy, like WAMR.
- Multiplayer for compiled programs "like a real OS": the link is a device any process opens by handle, the way a socket is, with no ownership by the game in front. Messages are delivered to each holder separately by port or channel, so a game and a service each get their own.

### nikola-j — 2026-11-09

**Owner decision, 2026-11-09:** a compiled program's status item is an icon with a state, plus an OPTIONAL described panel. The panel is a short list of rows the program hands the shell: text lines, buttons, a toggle or slider. The shell draws it in the desk popover or the control-centre card. A press reaches the program as a message. The program never draws into the bar. An app may use the icon alone (a tap opens the app), add text lines, or use the full panel.

### nikola-j — 2026-11-09

**Batch 4 on dev (4e8bc8852..bfe764cab).**
- **A native module picks an item** and reads it by its handle (d01da6e5a).
- **Compiled programs hold leases and devices by handle,** BLE and LoRaWAN included (dc6f674f2, 76d5dd75e).
- **The SDK:** `moy app` new/check/stubs/push/build, `check` run over every seed and fixture cart, and the theme's reads granted at the floor (24719e5e2..60714d748).
- **The browser store** seeds, imports and exports through the VM, and a big `.moy` streams (f1b38cd4f..61c5e32ce).
- **The review items:**
  - the generated permission table (391c2c4b0);
  - a built-in is known by its seed (eb57f46a8);
  - per-process WiFi lease rows (d9a96770f).
- **libm for P4 modules** (0f92c4846).
- **The T-Deck's stopped-run panel** answers the dev channel and every press (af6b25a94).
- **A driver's ring source names itself** (bfe764cab). Every reopen of BLE, LoRa, HTTP, MIDI or USB used to leak one of the input table's 8 ring slots. After about eight opens a driver went silent until reboot. The full suite found it once dev_handles opened drivers often enough.

Preflight is green. Board pass: Waveshare P4 118, Guition P4 110, T-Deck 109, Guition S3 102, 0 failed.

### nikola-j — 2026-11-09

**Owner decision, 2026-11-09:** the P4 desk at font scale 2 is not a target ("like cramming a desktop into a 512x300 screen"). No more work goes into it. The P4 as shipped (font scale 1) must not regress. Of the scale-2 work, only what fixes a real bug at every scale lands: the popover tap fix, and Wi-Fi listing more than six networks. The Music window and desk icon relayout for scale 2 (7fb790a17) is dropped.

### nikola-j — 2026-11-09

**Owner decision, 2026-11-09: how a native (ELF) cart draws.**
- **The kernel gives a surface:** a few appended rows. The module draws into its own buffer and presents it once a frame (`moy_present`, a screen-size query, perhaps a palette). Frames arrive as a system message on its event descriptor.
- **The game verbs are a library, not rows:** the SDK links libmoy's raster into the module, and it draws into that buffer. These are the same verbs and pixels as Lua and wasm, and a module may also write pixels directly.
- **The app API rows are as wasm's.**
- **The toolkit's `ui.*` rows** are un-deferred for native APPS later, as a separate step.

### nikola-j — 2026-11-09

**Landing state, 2026-11-09 (paused: the agents hit the weekly usage limit, which resets 2026-11-13).**

**Batch 5** is branch `b5pf` (tip 5efd664f1, worktree .claude/worktrees/b5pf), on dev bfe764cab. Preflight is green. The board pass is red on three memory-headroom checks:
- **T-Deck:** `test_a_run_with_wifi_and_ble_up_costs_at_most_a_constant` (MemoryError: could not start the run's thread);
- **Waveshare P4:** `test_the_wasm_engine_costs_the_idle_desk_at_most_a_constant` (free 261159 vs 272507);
- **Guition S3:** `test_a_lua_cart_after_a_wasm_run_keeps_its_sram` (sram_free_min 50915 vs 51799, fell back to PSRAM).

The Guition P4 passed. On the Guition S3, static internal RAM grew by only 368 B: `s_seed` 256 and `s_drbg` 100, the boot-seeded DRBG. So most of the loss is at run time. Suspects:
- mbedTLS allocating internally (no `MBEDTLS_*_MEM_ALLOC` in the boards' sdkconfig.board, so IDF's internal default) for the DRBG's HMAC context;
- the T-Deck starting BLE at boot for a picked keyboard (69169dfe7).

The investigation (worktree sramfix) stopped at the limit.

**Batch 6, stacked on batch 5, not yet built:**
- compiled status items: f1789a47e;
- the desk menu tap fix: e6a713dcc;
- popovers fit the glass, Wi-Fi past six networks: 1879e5291, dde691627;
- the popover restore debts: 8422b58f7;
- the radio link by port: 3b28a46aa, 1d1df4baf;
- the port send budget: e0300dfcf.

7fb790a17 (the scale-2 relayout) is dropped by the owner's decision.

**Stopped at the limit, to resume:**
- The native Player slice (the present rows plus libmoy linked in; worktree nativeplayer, mid-docs).
- The core-dump groundwork (worktree coredump, mid-build).
- `.claude/rules/boards.md`'s radio tag list needs `net` when the ports branch lands.

### nikola-j — 2026-11-09

**Owner decision (2026-11-09): `ui.*` is the same on every tier, in immediate mode.** A native (ELF) or WASI program links the toolkit as a library. It runs on the program's own task with its own toolkit state, draws into the program's own kernel surface, and the console composites that surface. A widget's answer comes back inline, as it does for Python. A page sent whole once a frame (`moy_ui_show`, tried on branch `uirows`, 241c3d2f1) was measured at about 0.1 ms per frame. It is not landing: its answers arrive one frame late, and it would hold the console's frame for a program's own work. This needs `native/moy_ui`'s global state made per instance.

**Also agreed the same day:**
- Lua, WASI and C services keep running through an S3 VM stop, whoever wrote them; only Python services pause.
- The media service starts on the first play and exits when playback stops. While it plays, it belongs to the system, not to the app that started it.
- Device handles, `send`/`recv`/`log` and the files/prefs calls move off the VM's task into the kernel, after the services work.

### nikola-j — 2026-11-09

**Batch 5 is on dev** (bfe764cab..eb0498275). Preflight is green, and the four-board pass is green: T-Deck 109, Waveshare P4 119, Guition S3 102, Guition P4 110 passed, 0 failed.

**What landed:**
- **Timers, WASI and devices:** timers, the WASI front, more device handles (usb, midi, camera, media, pins).
- **The threat review's decisions:** a cart that arrived as files asks on its first run; an app id must match its folder; the http prompt is reworded; the media handle is confined to the program's folders.
- **Hardening:** ELF hardening, crypto hygiene, and Ed25519 over vendored Monocypher.
- **Settings and docs:** a BLE keyboard is picked in Settings; the threat model; the app guide's "which tier for which work".
- **The memory guards, fixed at their causes:**
  - the frame copy engine is released at every run's end;
  - no LoRa state is made on a board without a radio;
  - the Waveshare's USB drive buffer moved to PSRAM;
  - the P4 idle-cost ledger now counts U-mode and the USB stack.

**Accepted:** the first wasm run of a boot leaves 228 B for good. It is created lazily, once per boot.

**Owner decision (2026-11-09): the files store lock is done now.** Compiled and Lua programs' files and prefs calls will run on their own task. That needs one store mutex, also taken by MicroPython's VfsFat and VfsLfs2 in our fork, a C mount table, per-call scratch, and a settings lock. The T-Deck's shared SD and panel bus gets a soak on glass.

### nikola-j — 2026-11-09

**Batch 6 is on dev** (eb0498275..1fc9f9c12). Preflight green. The four-board pass at 51b9317d had no failures: T-Deck 107, Waveshare P4 119, Guition S3 102, Guition P4 110 passed. The P4 pass on the final tip, with the desk radio fix, passed 119.

**What landed:**
- **Compiled programs:**
  - status items, drawn by the shell;
  - the native Player: the kernel gives a native game a screen;
  - the hop wake;
  - the WAMR import tables registered sorted, with fork c207804a pushed;
  - core dumps, with a coredump partition on every console board.
- **The desk and its popovers:** popovers sized at the font scale they draw at, paged calendars, and reopened popovers.
- **Networking and keys:**
  - the radio link is a device opened by port, with a per-port send budget;
  - the ESP-NOW link;
  - the soft-reset sweep;
  - media keys.
- **Services through an S3 VM stop:** Lua, WASI and C services keep running and only Python ones pause; compiled timers and alarms are the kernel's.
- **Music:** an on-demand C system service, with apps as its clients.
- **Permissions:** turning a permission off reaches every live run of that app.
- **The idle-memory guard:** core dumps keep about 4.4 KB internal, ledgered; 4.5 KB of statics moved to PSRAM in return.
- **The desk radio fix:** closing the Editor on the desk ends its run, and Music acts as the shell. Before this, Music on the dev site's desk started from the hero's Editor was refused. Typing on Add a station now lands in Address.

**Open:** on the T-Deck, Wi-Fi association fails in the suite after the ELF test, around the pkg download. The old eb0498275 image fails the same way.

**Next, batch 7, finished on branches:**
- the toolkit linked into native and WASI apps (immediate mode, same pixels on all three tiers);
- device handles in C (GPIO, pins, and the UART, SPI, I2C, PWM and ADC buses);
- send, recv and log in C;
- the files store lock, which passed a T-Deck soak.

### nikola-j — 2026-11-10

Batch 7 landed on dev (1fc9f9c12..c3bdecd07). Preflight is green; CI is running.

- **Kernel calls off the VM's task:**
  - send/recv/log, timers and `service_running` in C;
  - gpio, pins and the buses (uart, spi, i2c, pwm, adc) as C device handles;
  - files and prefs answered on the caller's task under one store lock, with a C volume table and the settings lock;
  - the clipboard lock.
- **One `ui.*` everywhere:** the toolkit is linked into native and WASI programs, at ordinals 119 and 120 (version 121).
- **Board pass:** all four boards passed, after the fixes below; the T-Deck full suite passed 106 with 0 failed.
  - The kernel device table moved to PSRAM at first open: it was 2 KB of internal .bss, and the idle wasm guard now has about 300 B of margin on the Guitions.
  - The roles test now proves prefs are answered here, with no hop.
  - The Zero's image builds with moy_input denied.

Batch 8 is stacking: the remaining device kinds, the radio book, the LEDC book, on/at, service_stop, status items, notes, items, browser ICY, and WASI in the browser's Terminal.

### nikola-j — 2026-11-10

Batch 8 landed on dev (c3bdecd07..fdc9a1b5c). Preflight is green, and on glass:

| board | passed | failed | notes |
|---|---|---|---|
| T-Deck | 109 | 0 | |
| Guition S3 | 102 | 0 | |
| Guition P4 | 110 | 0 | |
| Waveshare P4 | 119 | 0 | |
| T-Deck and Guition S3, wasm tests | 4 / 4 | 0 | re-run after the WAMR fix |

**What it brings:**
- lora, mic, midi, http, usb and ble handles in C;
- the radio book;
- the LEDC book;
- on/at, service_stop, status items, notes and items in C;
- browser ICY;
- WASI commands in the site Terminal.

**Fixes the board pass found:**
- **The station was started twice.** A console hold started the station twice, which tripled the slow association path on the P4s. The book is now the station's only start, and a polled dial waits 20 s.
- **A station left up with no holder.** `dev` had two meanings, and `link on` took no row. The kstop mark now has its own tag. Only the Zero's own station, the ESP-NOW link and a serving web console keep a station up. On-glass checks read the kernel's own wifi_status.
- **A WAMR fork bug.** ESP-IDF's `os_mmap` returned 8-aligned blocks, while AOT stack checks rely on 16-aligned data sections. The fork's moybyte-2.4.5 is now a7f7e18c, with a 64-byte mapping alignment and a test guarding it. It showed as `native stack overflow` on the Waveshare P4.
- **Internal statics** are 378 B below batch 7's on the Guition S3. The new tables live in PSRAM, made at first use.

**Recorded on #66:** the T-Deck stream cost profile. Next: a decoder-in-IRAM A/B, then a flash QIO question for the owner.

### nikola-j — 2026-11-10

Batch 9 landed on dev (fdc9a1b5c..f9db0f06c): preflight green; board pass tdeck 109/0, guition_s3 102/0, guition_p4 110/0, p4 118/1 -> the one failure was the on-glass test's host twin built at 320x240 instead of the P4's desk tier (fixed in f9db0f06c, p4+tdeck focused pass 31/0).

- the media handle; the ICY stream title
- the JS audit and the browser test fixes
- a browser frame takes one pointer change, so a slow frame keeps a double click and a drag's end (03697f950)
- the ui room carried through the Python-driven tick, so the browser's compiled app lies below the bar
- Mesh's first commits (moved to moybyte-org/carts as a Lua cart in batch 10)

### nikola-j — 2026-11-10

Batch 10 landed on dev (f9db0f06c..03feb5e78): preflight green (17m); board pass tdeck 109/0, p4 119/0, guition_s3 102/0, guition_p4 110/0.

- a media URL waits for the network; every outbound socket checks one gate (no more tcpip-mailbox fault on a fresh boot)
- a stream's decoder state and task stack are internal SRAM while it plays (T-Deck Brick Siege with a stream 51.0 -> 52.4 fps, #66)
- the polled WiFi wait; WAMR mappings span whole 64-byte lines (fork 3d56d06d)
- every app tier opts into the responsive surface with its own _layout(w, h, fs); a responsive app's ui draws in the shell's look on every tier
- a Lua service runs its app's shared scripts before its entry
- Mesh leaves the seed set for moybyte-org/carts as Moy Mesh (id moymesh, Lua); responsive on the desk
- the web host never cuts a root path; the desk's icon rows make room for their labels at every font scale

### nikola-j — 2026-11-10

Batch 12 landed on dev (8fcb42718..57dfc2d20): preflight green; board pass tdeck 109/0, p4 119/0, guition_s3 102/0, guition_p4 110/0.

- `moybyte.name()`: the console's name for apps
- Moy Mesh is a Meshtastic node: NodeInfo with name and PKI key, the nodes table, PKI DMs with ACK/NAK and retries, the 9 modem presets, frequency slots, up to 8 channels, `meshtastic.org/e/` links (host-tested against Meshtastic's own vectors)
- the console holds each app's key pair (`moybyte.key_make/key_public/key_shared`); the secret never reaches the app, uninstall wipes it
- the CI order leak (a test's leftover wake) fixed, with a guard

The Moy Mesh design (with DMs and channels) is approved; its toolkit pieces are being built, and the on-air test against Meshtastic 2.7.26 is running.

### nikola-j — 2026-11-11

Batch 13 landed on dev (57dfc2d20..4684a641d): preflight green. Board pass on 4eff3f1c: tdeck 109/0, guition_s3 102/0, guition_p4 110/0, p4 115/1. The p4 failure was test_bluetooth_stops_and_starts_again, a task-watchdog reset in ble.stop(); it passed on re-run, and nothing in the batch touches BLE.

- Desk windows kept apart: a window under another no longer leaves its pixels on the upper one's strip; opening an app no longer renames the other windows' project; an unfocused window hears no keys.
- Browser audio: every sample once, at the AudioContext's rate, with one resample in C. A dry ring is silence. Over 60 s the drops went from 2.6–5.3 s to 0.
- App covers on Play and Apps; the T-Deck's PICO-8 carts regenerated with their label covers.
- Lua status items; the browser store's walk is I/O only, which fixes a depth off-by-one.
- The Zero image: about 108 KB freed (frozen manifest, btree/framebuf, PPP, log ceiling), with 98 KB headroom.
- Moy Mesh toolkit parts 1–3: bubble, signal, popover wash/anchor/button row, list secondary/check/two-line/badges/monograms, snap, note, tag, field details, the tap floor (Guition), page titles in the bar, moybyte.name on the compiled tiers.

Also measured: the web console's cost on the P4 with the desk live (#58); moved to #256.

### nikola-j — 2026-11-11

Batch 14 landed on dev (4684a641d..6f1190076): preflight green. Board pass on 91e85c8d: tdeck 109/0, guition_s3 102/0, guition_p4 109/0, p4 117/1. The p4 failure was test_elf_modules_run_isolated_in_u_mode: a C6 SDIO log line was spliced into its output. It passed on re-run; the tests-only fixes after that pass do not change the image.

- Moy Mesh's window, to the approved design: threads, DMs in four key states, nodes, radio presets/region/name, and links pasted and applied. Tile 27 allows a no-key DM, labelled "Not private". Tile 28 holds sends while a changed key waits. Its icon is a chat bubble with radio arcs.
- `moybyte.clock()`: Unix seconds on every tier (Python, Lua, wasm, WASI, native), with local time through the console. The board's `os.time()` counts from 2000, and app_api_v1 §9 is corrected.
- Toolkit: paste into a focused field on every tier, snap that settles, a following history with "Older messages", the desk card ring, and the tap floor on every value row (Guition). A value wider than its row is cut. A popover's button row is stable.
- The device handle's generation is 25 bits (no ABA within a process).
- Wasm hardening: the fork's pin is 7011ffb8, which fixes four loader bugs found by fuzzing. Three import-check bugs are fixed, and the fuzz corpus replays in the suite.

### nikola-j — 2026-11-11

Released as **v0.18** (2026-11-11, a9d5126b1): https://github.com/moybyte-org/moybyte/releases/tag/v0.18. Master's CI, web E2E, Pages and the firmware build are green. The capstone: Moy Mesh v1 is published in moybyte-org/carts (https://github.com/moybyte-org/carts/releases/tag/moymesh-v1, mirrored on its Pages). It runs on the T-Deck, set up for Mesh Serbia (EU_868, MediumFast, channel Srbija). The hardware checks moved to #257. A T-Deck input fix found after the cut (cart apps' fields didn't take WASD or the trackball) follows as v0.18.1.

### nikola-j — 2026-11-19

Owner, 2026-11-19, a later feature: dynamic scheduling across both cores. FreeRTOS SMP already runs an unpinned task on whichever core is free; the console pins most of its tasks today (WiFi and input on core 0, the frame's on core 1). Wanted: each pin justified or removed, so work flows to the free core. First step taken now: a native game's `par` lane threads are unpinned, at a priority just below the frame's own work.
