# Status matrix — moybyte-org/moybyte

_The GitHub issues as `tools/sync_issues.py` last mirrored them, 2026-11-28 00:01, frozen: the repository is gone from GitHub. See `README.md` beside this file._

**Readiness ladder** (the `maturity:*` axis):

- ① **idea** — unspecced concept
- ② **spec** — design settled, not built
- ③ **prototype** — partial / rough / spike
- ④ **host** — works in the host sim, not device-verified
- ⑤ **device** — verified on real hardware
- ⑥ **hardened** — on-glass verified, in the shipped seed

**Build requirement** (the `build:*` axis — what it takes to advance the work):

- 🟢 **host** — buildable + testable here, no device
- 🟡 **host-partial** — host leg workable, device leg blocked
- 🔴 **device** — needs firmware / native C / on-glass / radio

⏳ = living **tracker** issue (continuously updated, not a one-shot task). Status flags: `blocked`, `pending-decision`, `pending-testing`.

---

## By area

### area:launcher (5)

| Maturity | Issue | What |
|---|---|---|
| ⑥ hardened | [#105](https://github.com/moybyte-org/moybyte/issues/105) | [tracker] Launcher & home — run-grid, Make tile, top bar, wallpaper ⏳ |
| ② spec | [#247](https://github.com/moybyte-org/moybyte/issues/247) | Themes: the ricing themes (Luna, Coast, Pico, Bench, Adw) as packages in moybyte-org/carts |
| ① idea | [#129](https://github.com/moybyte-org/moybyte/issues/129) | First-boot experience (OOBE): setup + a 60-second first-make hook 🟢 |
| ① idea | [#142](https://github.com/moybyte-org/moybyte/issues/142) | Charm: the resident creature — a mascot that lives in the machine 🟢 |
| ① idea | [#145](https://github.com/moybyte-org/moybyte/issues/145) | Charm: time & seasons — the machine feels inhabited 🟡 |

### area:editor (13)

| Maturity | Issue | What |
|---|---|---|
| ③ prototype | [#88](https://github.com/moybyte-org/moybyte/issues/88) | [tracker] Authoring & editors — the Editor app and its tabs ⏳ |
| ③ prototype | [#91](https://github.com/moybyte-org/moybyte/issues/91) | [tracker] Map editor — status & gaps ⏳ |
| ③ prototype | [#92](https://github.com/moybyte-org/moybyte/issues/92) | [tracker] Music editor — status & gaps ⏳ |
| ③ prototype | [#94](https://github.com/moybyte-org/moybyte/issues/94) | [tracker] Config editor ("Make it mine" cards) — status & gaps ⏳ |
| ③ prototype | [#132](https://github.com/moybyte-org/moybyte/issues/132) | System clipboard: copy/paste across apps (Writer / Sheets / code / Paint) 🟢 |
| ② spec | [#212](https://github.com/moybyte-org/moybyte/issues/212) | Debug mode: breakpoints, live inspection, and a runaway-cart watchdog on one hook 🟡 |
| ① idea | [#136](https://github.com/moybyte-org/moybyte/issues/136) | Version time machine: kid-facing history browser over the op-history journal 🟢 |
| ① idea | [#171](https://github.com/moybyte-org/moybyte/issues/171) | Music editor: multi-channel authoring over the #170 model |
| ① idea | [#228](https://github.com/moybyte-org/moybyte/issues/228) | 3D for carts: scene functions in moy-spec (Jet in libmoy), then a model and level editor |
| ① idea | [#241](https://github.com/moybyte-org/moybyte/issues/241) | Look: restyle the Editor's Config, Blocks, Map, Scene and Music tabs |
| ① idea | [#242](https://github.com/moybyte-org/moybyte/issues/242) | Input conventions 🟡 |
| ① idea | [#263](https://github.com/moybyte-org/moybyte/issues/263) | Code tab: completion with docs and argument fields, and a T-Deck tool row that fits |
| ① idea | [#267](https://github.com/moybyte-org/moybyte/issues/267) | Write C on the console: a dev-loop compiler on the P4 and in the browser, the store for what ships |

### area:wm (5)

| Maturity | Issue | What |
|---|---|---|
| ③ prototype | [#132](https://github.com/moybyte-org/moybyte/issues/132) | System clipboard: copy/paste across apps (Writer / Sheets / code / Paint) 🟢 |
| ③ prototype | [#352](https://github.com/moybyte-org/moybyte/issues/352) | UI tree: what the plan left (one checklist) |
| ① idea | [#146](https://github.com/moybyte-org/moybyte/issues/146) | Charm: microinteraction polish — press states, window-open, light as a voice 🟡 |
| ① idea | [#237](https://github.com/moybyte-org/moybyte/issues/237) | Charm: a busy indicator — the console shows when it's working |
| ① idea | [#242](https://github.com/moybyte-org/moybyte/issues/242) | Input conventions 🟡 |

### area:player (2)

| Maturity | Issue | What |
|---|---|---|
| ① idea | [#126](https://github.com/moybyte-org/moybyte/issues/126) | On-device capture: P4 screenshots and video via the hardware H.264 encoder 🟢 |
| ① idea | [#143](https://github.com/moybyte-org/moybyte/issues/143) | Charm: friendly failure — every dead-end screen is a warm one 🟢 |

### area:blocks (1)

| Maturity | Issue | What |
|---|---|---|
| ⑤ device | [#93](https://github.com/moybyte-org/moybyte/issues/93) | [tracker] Blocks editor & language — status & gaps ⏳ |

### area:carts (13)

| Maturity | Issue | What |
|---|---|---|
| ⑥ hardened | [#95](https://github.com/moybyte-org/moybyte/issues/95) | [tracker] Carts & runtimes — the .moy format, cart API, runtimes ⏳ |
| ③ prototype | [#122](https://github.com/moybyte-org/moybyte/issues/122) | Online cart sharing: publish / browse / download — the community gallery |
| ② spec | [#212](https://github.com/moybyte-org/moybyte/issues/212) | Debug mode: breakpoints, live inspection, and a runaway-cart watchdog on one hook 🟡 |
| ② spec | [#231](https://github.com/moybyte-org/moybyte/issues/231) | File picker for compiled carts: a user's file or folder, read or read-write, granted by the console 🔴 |
| ① idea | [#125](https://github.com/moybyte-org/moybyte/issues/125) | Device: publish flow — upload your cart from the console 🟡 |
| ① idea | [#127](https://github.com/moybyte-org/moybyte/issues/127) | Project backup / export / import — get kid projects off the device 🟢 |
| ① idea | [#134](https://github.com/moybyte-org/moybyte/issues/134) | Online leaderboards for the seed carts 🟡 |
| ① idea | [#195](https://github.com/moybyte-org/moybyte/issues/195) | Web: play and remix a gallery cart in the browser - the browser leg of cart sharing 🟢 |
| ① idea | [#226](https://github.com/moybyte-org/moybyte/issues/226) | Seed carts and console features: 2048, Game Night, Piano, time-aware carts, idle screensaver, pin lab 🟡 |
| ① idea | [#228](https://github.com/moybyte-org/moybyte/issues/228) | 3D for carts: scene functions in moy-spec (Jet in libmoy), then a model and level editor |
| ① idea | [#262](https://github.com/moybyte-org/moybyte/issues/262) | A GitHub Action that turns any repo into a cart store, with each cart playable on the web |
| ① idea | [#267](https://github.com/moybyte-org/moybyte/issues/267) | Write C on the console: a dev-loop compiler on the P4 and in the browser, the store for what ships |
| ① idea | [#268](https://github.com/moybyte-org/moybyte/issues/268) | Sealed Python: run a cart's main.py in its own sandboxed MicroPython (wasm on the S3s, U-mode ELF on the P4s) |

### area:apps (8)

| Maturity | Issue | What |
|---|---|---|
| ③ prototype | [#352](https://github.com/moybyte-org/moybyte/issues/352) | UI tree: what the plan left (one checklist) |
| ② spec | [#131](https://github.com/moybyte-org/moybyte/issues/131) | Multi-kid profiles: per-kid projects, saves, theme ('who's playing?') `pending-decision` |
| ② spec | [#353](https://github.com/moybyte-org/moybyte/issues/353) | Small fixes (one checklist) |
| ① idea | [#20](https://github.com/moybyte-org/moybyte/issues/20) | Add guided quest system for progressive creative-computer learning 🟢 `pending-decision` |
| ① idea | [#128](https://github.com/moybyte-org/moybyte/issues/128) | On-device Help app: the cart API manual as a system app 🟢 |
| ① idea | [#137](https://github.com/moybyte-org/moybyte/issues/137) | Web browser system app: browse the real web through a simplifying proxy |
| ① idea | [#139](https://github.com/moybyte-org/moybyte/issues/139) | Device Browser app: MoyDoc renderer + navigation 🟢 |
| ① idea | [#226](https://github.com/moybyte-org/moybyte/issues/226) | Seed carts and console features: 2048, Game Night, Piano, time-aware carts, idle screensaver, pin lab 🟡 |

### area:audio (7)

| Maturity | Issue | What |
|---|---|---|
| ⑤ device | [#97](https://github.com/moybyte-org/moybyte/issues/97) | [tracker] Audio engine — sfx/music playback + samples ⏳ |
| ③ prototype | [#92](https://github.com/moybyte-org/moybyte/issues/92) | [tracker] Music editor — status & gaps ⏳ |
| ① idea | [#70](https://github.com/moybyte-org/moybyte/issues/70) | Sound packs: recorded voice clips in numbered slots any cart can play (recorder cart + engine PCM voice) 🟡 |
| ① idea | [#141](https://github.com/moybyte-org/moybyte/issues/141) | Charm: sound identity — boot chime + themeable system sound pack 🟡 |
| ① idea | [#171](https://github.com/moybyte-org/moybyte/issues/171) | Music editor: multi-channel authoring over the #170 model |
| ① idea | [#253](https://github.com/moybyte-org/moybyte/issues/253) | Idea: LE Audio earbuds on the P4 boards (via esp32-p4-c6-le-audio) 🔴 |
| ① idea | [#254](https://github.com/moybyte-org/moybyte/issues/254) | The browser console's hardware: the person's from the browser, the world's from the board |

### area:input (9)

| Maturity | Issue | What |
|---|---|---|
| ⑤ device | [#98](https://github.com/moybyte-org/moybyte/issues/98) | [tracker] Input — keyboard / trackball / touch across form factors ⏳ |
| ③ prototype | [#26](https://github.com/moybyte-org/moybyte/issues/26) | External Bluetooth (BLE) keyboard / mouse / joypad support 🔴 |
| ② spec | [#239](https://github.com/moybyte-org/moybyte/issues/239) | Input: an on-screen keyboard on the boards, for touch-only and gamepad text entry |
| ② spec | [#275](https://github.com/moybyte-org/moybyte/issues/275) | Input: every input on every board, the minimum controller, and keyboard/controller decisions |
| ① idea | [#83](https://github.com/moybyte-org/moybyte/issues/83) | P4: USB-HID host — external keyboard / mouse / gamepad (the desktop board has no built-in input) 🔴 |
| ① idea | [#213](https://github.com/moybyte-org/moybyte/issues/213) | Hardware tiers: a 320x240 player format and a P4-based dev board `pending-decision` |
| ① idea | [#238](https://github.com/moybyte-org/moybyte/issues/238) | Browser: use a console in the way that fits the device it's viewed from |
| ① idea | [#242](https://github.com/moybyte-org/moybyte/issues/242) | Input conventions 🟡 |
| ① idea | [#255](https://github.com/moybyte-org/moybyte/issues/255) | A shared clipboard between the browser console and the boards |

### area:multiplayer (3)

| Maturity | Issue | What |
|---|---|---|
| ⑤ device | [#99](https://github.com/moybyte-org/moybyte/issues/99) | [tracker] Multiplayer & sharing — local co-op + ESP-NOW ⏳ |
| ② spec | [#350](https://github.com/moybyte-org/moybyte/issues/350) | Radio messages: one radio service in its own task, two lanes, ports that start services |
| ① idea | [#134](https://github.com/moybyte-org/moybyte/issues/134) | Online leaderboards for the seed carts 🟡 |

### area:webview (6)

| Maturity | Issue | What |
|---|---|---|
| ① idea | [#195](https://github.com/moybyte-org/moybyte/issues/195) | Web: play and remix a gallery cart in the browser - the browser leg of cart sharing 🟢 |
| ① idea | [#221](https://github.com/moybyte-org/moybyte/issues/221) | M5Stack Cardputer: a launcher-flashed, OTA-less store companion with a face — and why it is not a console board 🔴 `pending-decision` |
| ① idea | [#238](https://github.com/moybyte-org/moybyte/issues/238) | Browser: use a console in the way that fits the device it's viewed from |
| ① idea | [#254](https://github.com/moybyte-org/moybyte/issues/254) | The browser console's hardware: the person's from the browser, the world's from the board |
| ① idea | [#255](https://github.com/moybyte-org/moybyte/issues/255) | A shared clipboard between the browser console and the boards |
| ① idea | [#256](https://github.com/moybyte-org/moybyte/issues/256) | The browser console and its board: a background service like SSH, and a live socket |

### area:perf (6)

| Maturity | Issue | What |
|---|---|---|
| ⑥ hardened | [#66](https://github.com/moybyte-org/moybyte/issues/66) | Performance story log: bisects, A/Bs and deep dives behind docs/perf/ledger.md ⏳ |
| ⑤ device | [#77](https://github.com/moybyte-org/moybyte/issues/77) | Performance: native-gap lever roadmap (frameskip / -Ofast / SRAM working set / moy_gfx IRAM / dual-core) 🔴 ⏳ |
| ① idea | [#235](https://github.com/moybyte-org/moybyte/issues/235) | Storage: the littlefs levers left after #198 — store aging, a sharded /moy/carts, FAT for regenerable data, QIO flash 🔴 |
| ① idea | [#248](https://github.com/moybyte-org/moybyte/issues/248) | Guition P4: popover close reads 67 ms after a fresh boot, 36 ms deep in a session; the gc heap never gives an area back 🔴 |
| ① idea | [#249](https://github.com/moybyte-org/moybyte/issues/249) | Next perf phase: what #243 and the 2026-11 refactor left 🔴 |
| ① idea | [#250](https://github.com/moybyte-org/moybyte/issues/250) | The FPS chip costs 1.6 ms a frame on the T-Deck 🔴 |

### area:p4 (6)

| Maturity | Issue | What |
|---|---|---|
| ⑤ device | [#58](https://github.com/moybyte-org/moybyte/issues/58) | Port firmware to ESP32-P4 (WIFI6-Touch-LCD-7B) — a second device backend, not a replacement 🔴 ⏳ |
| ③ prototype | [#26](https://github.com/moybyte-org/moybyte/issues/26) | External Bluetooth (BLE) keyboard / mouse / joypad support 🔴 |
| ① idea | [#83](https://github.com/moybyte-org/moybyte/issues/83) | P4: USB-HID host — external keyboard / mouse / gamepad (the desktop board has no built-in input) 🔴 |
| ① idea | [#248](https://github.com/moybyte-org/moybyte/issues/248) | Guition P4: popover close reads 67 ms after a fresh boot, 36 ms deep in a session; the gc heap never gives an area back 🔴 |
| ① idea | [#253](https://github.com/moybyte-org/moybyte/issues/253) | Idea: LE Audio earbuds on the P4 boards (via esp32-p4-c6-le-audio) 🔴 |
| ① idea | [#267](https://github.com/moybyte-org/moybyte/issues/267) | Write C on the console: a dev-loop compiler on the P4 and in the browser, the store for what ships |

### area:tdeck (3)

| Maturity | Issue | What |
|---|---|---|
| ① idea | [#130](https://github.com/moybyte-org/moybyte/issues/130) | Power management: idle dim/sleep, low-battery save + warn (T-Deck) 🔴 |
| ① idea | [#263](https://github.com/moybyte-org/moybyte/issues/263) | Code tab: completion with docs and argument fields, and a T-Deck tool row that fits |
| ① idea | [#273](https://github.com/moybyte-org/moybyte/issues/273) | The T-Deck's screen saver: redesign it |

### area:hardware (11)

| Maturity | Issue | What |
|---|---|---|
| ⑤ device | [#257](https://github.com/moybyte-org/moybyte/issues/257) | Hardware checks waiting on cables: the Waveshare USB drive, the Guition P4's high-speed port and its C6 |
| ② spec | [#276](https://github.com/moybyte-org/moybyte/issues/276) | C3 Zero: internal RAM under an SSH session — the editor's buffer, IRAM to flash, a small-block zone, a stack audit |
| ② spec | [#277](https://github.com/moybyte-org/moybyte/issues/277) | Shell: moyterm's commands in Moybyte — text tools as C built-ins, network as service faces, hardware over leases |
| ② spec | [#278](https://github.com/moybyte-org/moybyte/issues/278) | Any S3 or C3 board: one image per chip family, the board as a profile, drivers as packages |
| ② spec | [#320](https://github.com/moybyte-org/moybyte/issues/320) | Installed code runs in place from flash: a code area on every board, and how native code reaches a Zero |
| ① idea | [#9](https://github.com/moybyte-org/moybyte/issues/9) | Lego support `pending-decision` |
| ① idea | [#213](https://github.com/moybyte-org/moybyte/issues/213) | Hardware tiers: a 320x240 player format and a P4-based dev board `pending-decision` |
| ① idea | [#221](https://github.com/moybyte-org/moybyte/issues/221) | M5Stack Cardputer: a launcher-flashed, OTA-less store companion with a face — and why it is not a console board 🔴 `pending-decision` |
| ① idea | [#235](https://github.com/moybyte-org/moybyte/issues/235) | Storage: the littlefs levers left after #198 — store aging, a sharded /moy/carts, FAT for regenerable data, QIO flash 🔴 |
| ① idea | [#252](https://github.com/moybyte-org/moybyte/issues/252) | A virtual board in the browser console: pins, wires and parts |
| ① idea | [#254](https://github.com/moybyte-org/moybyte/issues/254) | The browser console's hardware: the person's from the browser, the world's from the board |

### area:tooling (8)

| Maturity | Issue | What |
|---|---|---|
| ② spec | [#354](https://github.com/moybyte-org/moybyte/issues/354) | After v0.21: the order of work ⏳ |
| ② spec | [#277](https://github.com/moybyte-org/moybyte/issues/277) | Shell: moyterm's commands in Moybyte — text tools as C built-ins, network as service faces, hardware over leases |
| ② spec | [#351](https://github.com/moybyte-org/moybyte/issues/351) | Testing 2026-12: one full, fast board suite on every board, logic on the host, perf as tests |
| ① idea | [#123](https://github.com/moybyte-org/moybyte/issues/123) | Cart gallery server: moderated index + hosting (OTA-manifest pattern) 🟢 |
| ① idea | [#138](https://github.com/moybyte-org/moybyte/issues/138) | Browser proxy server: fetch → simplify → MoyDoc transcoder 🟢 |
| ① idea | [#262](https://github.com/moybyte-org/moybyte/issues/262) | A GitHub Action that turns any repo into a cart store, with each cart playable on the web |
| ① idea | [#267](https://github.com/moybyte-org/moybyte/issues/267) | Write C on the console: a dev-loop compiler on the P4 and in the browser, the store for what ships |
| ① idea | [#272](https://github.com/moybyte-org/moybyte/issues/272) | Automated UI exploration: walk the UI tree's actions, check every screen, seeded monkey 🟢 |

### area:docs (1)

| Maturity | Issue | What |
|---|---|---|
| ① idea | [#128](https://github.com/moybyte-org/moybyte/issues/128) | On-device Help app: the cart API manual as a system app 🟢 |

### area:charm (10)

| Maturity | Issue | What |
|---|---|---|
| ① idea | [#140](https://github.com/moybyte-org/moybyte/issues/140) | [tracker] Charm & personality — the OS as something kids love ⏳ |
| ① idea | [#141](https://github.com/moybyte-org/moybyte/issues/141) | Charm: sound identity — boot chime + themeable system sound pack 🟡 |
| ① idea | [#142](https://github.com/moybyte-org/moybyte/issues/142) | Charm: the resident creature — a mascot that lives in the machine 🟢 |
| ① idea | [#143](https://github.com/moybyte-org/moybyte/issues/143) | Charm: friendly failure — every dead-end screen is a warm one 🟢 |
| ① idea | [#144](https://github.com/moybyte-org/moybyte/issues/144) | Charm: celebrations & milestones — confetti where it's earned 🟢 |
| ① idea | [#145](https://github.com/moybyte-org/moybyte/issues/145) | Charm: time & seasons — the machine feels inhabited 🟡 |
| ① idea | [#146](https://github.com/moybyte-org/moybyte/issues/146) | Charm: microinteraction polish — press states, window-open, light as a voice 🟡 |
| ① idea | [#148](https://github.com/moybyte-org/moybyte/issues/148) | Charm: hidden depth — rare boots, Konami code, playable credits 🟢 |
| ① idea | [#237](https://github.com/moybyte-org/moybyte/issues/237) | Charm: a busy indicator — the console shows when it's working |
| ① idea | [#273](https://github.com/moybyte-org/moybyte/issues/273) | The T-Deck's screen saver: redesign it |

### unclassified (3)

| Maturity | Issue | What |
|---|---|---|
| ⑤ device | [#158](https://github.com/moybyte-org/moybyte/issues/158) | Compiled carts (WebAssembly): the tier, its tracker and its measurements 🔴 |
| ① idea | [#135](https://github.com/moybyte-org/moybyte/issues/135) | Localization: non-ASCII glyphs (Cyrillic/accented) + translatable shell strings 🟡 |
| · — | [#119](https://github.com/moybyte-org/moybyte/issues/119) | Terminal: device SSH client (connect-out) — R&D 🔴 |

---

## Ready to work (64)

_Open, non-tracker issues that are neither `blocked` nor `pending-decision` — sorted most-mature first (closest to shipping at the top)._

| Maturity | Issue | What |
|---|---|---|
| ⑤ device | [#158](https://github.com/moybyte-org/moybyte/issues/158) | Compiled carts (WebAssembly): the tier, its tracker and its measurements 🔴 |
| ⑤ device | [#257](https://github.com/moybyte-org/moybyte/issues/257) | Hardware checks waiting on cables: the Waveshare USB drive, the Guition P4's high-speed port and its C6 |
| ③ prototype | [#26](https://github.com/moybyte-org/moybyte/issues/26) | External Bluetooth (BLE) keyboard / mouse / joypad support 🔴 |
| ③ prototype | [#122](https://github.com/moybyte-org/moybyte/issues/122) | Online cart sharing: publish / browse / download — the community gallery |
| ③ prototype | [#132](https://github.com/moybyte-org/moybyte/issues/132) | System clipboard: copy/paste across apps (Writer / Sheets / code / Paint) 🟢 |
| ③ prototype | [#352](https://github.com/moybyte-org/moybyte/issues/352) | UI tree: what the plan left (one checklist) |
| ② spec | [#212](https://github.com/moybyte-org/moybyte/issues/212) | Debug mode: breakpoints, live inspection, and a runaway-cart watchdog on one hook 🟡 |
| ② spec | [#231](https://github.com/moybyte-org/moybyte/issues/231) | File picker for compiled carts: a user's file or folder, read or read-write, granted by the console 🔴 |
| ② spec | [#239](https://github.com/moybyte-org/moybyte/issues/239) | Input: an on-screen keyboard on the boards, for touch-only and gamepad text entry |
| ② spec | [#247](https://github.com/moybyte-org/moybyte/issues/247) | Themes: the ricing themes (Luna, Coast, Pico, Bench, Adw) as packages in moybyte-org/carts |
| ② spec | [#275](https://github.com/moybyte-org/moybyte/issues/275) | Input: every input on every board, the minimum controller, and keyboard/controller decisions |
| ② spec | [#276](https://github.com/moybyte-org/moybyte/issues/276) | C3 Zero: internal RAM under an SSH session — the editor's buffer, IRAM to flash, a small-block zone, a stack audit |
| ② spec | [#277](https://github.com/moybyte-org/moybyte/issues/277) | Shell: moyterm's commands in Moybyte — text tools as C built-ins, network as service faces, hardware over leases |
| ② spec | [#278](https://github.com/moybyte-org/moybyte/issues/278) | Any S3 or C3 board: one image per chip family, the board as a profile, drivers as packages |
| ② spec | [#320](https://github.com/moybyte-org/moybyte/issues/320) | Installed code runs in place from flash: a code area on every board, and how native code reaches a Zero |
| ② spec | [#350](https://github.com/moybyte-org/moybyte/issues/350) | Radio messages: one radio service in its own task, two lanes, ports that start services |
| ② spec | [#351](https://github.com/moybyte-org/moybyte/issues/351) | Testing 2026-12: one full, fast board suite on every board, logic on the host, perf as tests |
| ② spec | [#353](https://github.com/moybyte-org/moybyte/issues/353) | Small fixes (one checklist) |
| ① idea | [#70](https://github.com/moybyte-org/moybyte/issues/70) | Sound packs: recorded voice clips in numbered slots any cart can play (recorder cart + engine PCM voice) 🟡 |
| ① idea | [#83](https://github.com/moybyte-org/moybyte/issues/83) | P4: USB-HID host — external keyboard / mouse / gamepad (the desktop board has no built-in input) 🔴 |
| ① idea | [#123](https://github.com/moybyte-org/moybyte/issues/123) | Cart gallery server: moderated index + hosting (OTA-manifest pattern) 🟢 |
| ① idea | [#125](https://github.com/moybyte-org/moybyte/issues/125) | Device: publish flow — upload your cart from the console 🟡 |
| ① idea | [#126](https://github.com/moybyte-org/moybyte/issues/126) | On-device capture: P4 screenshots and video via the hardware H.264 encoder 🟢 |
| ① idea | [#127](https://github.com/moybyte-org/moybyte/issues/127) | Project backup / export / import — get kid projects off the device 🟢 |
| ① idea | [#128](https://github.com/moybyte-org/moybyte/issues/128) | On-device Help app: the cart API manual as a system app 🟢 |
| ① idea | [#129](https://github.com/moybyte-org/moybyte/issues/129) | First-boot experience (OOBE): setup + a 60-second first-make hook 🟢 |
| ① idea | [#130](https://github.com/moybyte-org/moybyte/issues/130) | Power management: idle dim/sleep, low-battery save + warn (T-Deck) 🔴 |
| ① idea | [#134](https://github.com/moybyte-org/moybyte/issues/134) | Online leaderboards for the seed carts 🟡 |
| ① idea | [#135](https://github.com/moybyte-org/moybyte/issues/135) | Localization: non-ASCII glyphs (Cyrillic/accented) + translatable shell strings 🟡 |
| ① idea | [#136](https://github.com/moybyte-org/moybyte/issues/136) | Version time machine: kid-facing history browser over the op-history journal 🟢 |
| ① idea | [#137](https://github.com/moybyte-org/moybyte/issues/137) | Web browser system app: browse the real web through a simplifying proxy |
| ① idea | [#138](https://github.com/moybyte-org/moybyte/issues/138) | Browser proxy server: fetch → simplify → MoyDoc transcoder 🟢 |
| ① idea | [#139](https://github.com/moybyte-org/moybyte/issues/139) | Device Browser app: MoyDoc renderer + navigation 🟢 |
| ① idea | [#141](https://github.com/moybyte-org/moybyte/issues/141) | Charm: sound identity — boot chime + themeable system sound pack 🟡 |
| ① idea | [#142](https://github.com/moybyte-org/moybyte/issues/142) | Charm: the resident creature — a mascot that lives in the machine 🟢 |
| ① idea | [#143](https://github.com/moybyte-org/moybyte/issues/143) | Charm: friendly failure — every dead-end screen is a warm one 🟢 |
| ① idea | [#144](https://github.com/moybyte-org/moybyte/issues/144) | Charm: celebrations & milestones — confetti where it's earned 🟢 |
| ① idea | [#145](https://github.com/moybyte-org/moybyte/issues/145) | Charm: time & seasons — the machine feels inhabited 🟡 |
| ① idea | [#146](https://github.com/moybyte-org/moybyte/issues/146) | Charm: microinteraction polish — press states, window-open, light as a voice 🟡 |
| ① idea | [#148](https://github.com/moybyte-org/moybyte/issues/148) | Charm: hidden depth — rare boots, Konami code, playable credits 🟢 |
| ① idea | [#171](https://github.com/moybyte-org/moybyte/issues/171) | Music editor: multi-channel authoring over the #170 model |
| ① idea | [#195](https://github.com/moybyte-org/moybyte/issues/195) | Web: play and remix a gallery cart in the browser - the browser leg of cart sharing 🟢 |
| ① idea | [#226](https://github.com/moybyte-org/moybyte/issues/226) | Seed carts and console features: 2048, Game Night, Piano, time-aware carts, idle screensaver, pin lab 🟡 |
| ① idea | [#228](https://github.com/moybyte-org/moybyte/issues/228) | 3D for carts: scene functions in moy-spec (Jet in libmoy), then a model and level editor |
| ① idea | [#235](https://github.com/moybyte-org/moybyte/issues/235) | Storage: the littlefs levers left after #198 — store aging, a sharded /moy/carts, FAT for regenerable data, QIO flash 🔴 |
| ① idea | [#237](https://github.com/moybyte-org/moybyte/issues/237) | Charm: a busy indicator — the console shows when it's working |
| ① idea | [#238](https://github.com/moybyte-org/moybyte/issues/238) | Browser: use a console in the way that fits the device it's viewed from |
| ① idea | [#241](https://github.com/moybyte-org/moybyte/issues/241) | Look: restyle the Editor's Config, Blocks, Map, Scene and Music tabs |
| ① idea | [#242](https://github.com/moybyte-org/moybyte/issues/242) | Input conventions 🟡 |
| ① idea | [#248](https://github.com/moybyte-org/moybyte/issues/248) | Guition P4: popover close reads 67 ms after a fresh boot, 36 ms deep in a session; the gc heap never gives an area back 🔴 |
| ① idea | [#249](https://github.com/moybyte-org/moybyte/issues/249) | Next perf phase: what #243 and the 2026-11 refactor left 🔴 |
| ① idea | [#250](https://github.com/moybyte-org/moybyte/issues/250) | The FPS chip costs 1.6 ms a frame on the T-Deck 🔴 |
| ① idea | [#252](https://github.com/moybyte-org/moybyte/issues/252) | A virtual board in the browser console: pins, wires and parts |
| ① idea | [#253](https://github.com/moybyte-org/moybyte/issues/253) | Idea: LE Audio earbuds on the P4 boards (via esp32-p4-c6-le-audio) 🔴 |
| ① idea | [#254](https://github.com/moybyte-org/moybyte/issues/254) | The browser console's hardware: the person's from the browser, the world's from the board |
| ① idea | [#255](https://github.com/moybyte-org/moybyte/issues/255) | A shared clipboard between the browser console and the boards |
| ① idea | [#256](https://github.com/moybyte-org/moybyte/issues/256) | The browser console and its board: a background service like SSH, and a live socket |
| ① idea | [#262](https://github.com/moybyte-org/moybyte/issues/262) | A GitHub Action that turns any repo into a cart store, with each cart playable on the web |
| ① idea | [#263](https://github.com/moybyte-org/moybyte/issues/263) | Code tab: completion with docs and argument fields, and a T-Deck tool row that fits |
| ① idea | [#267](https://github.com/moybyte-org/moybyte/issues/267) | Write C on the console: a dev-loop compiler on the P4 and in the browser, the store for what ships |
| ① idea | [#268](https://github.com/moybyte-org/moybyte/issues/268) | Sealed Python: run a cart's main.py in its own sandboxed MicroPython (wasm on the S3s, U-mode ELF on the P4s) |
| ① idea | [#272](https://github.com/moybyte-org/moybyte/issues/272) | Automated UI exploration: walk the UI tree's actions, check every screen, seeded monkey 🟢 |
| ① idea | [#273](https://github.com/moybyte-org/moybyte/issues/273) | The T-Deck's screen saver: redesign it |
| · — | [#119](https://github.com/moybyte-org/moybyte/issues/119) | Terminal: device SSH client (connect-out) — R&D 🔴 |

---

## Buildable on host (26)

_Open, non-tracker issues tagged `build:host` (🟢) or `build:host-partial` (🟡) — workable on a host-only dev box with no firmware build, C toolchain, or device to flash. Sorted host-first, then most-mature._

| Maturity | Issue | What |
|---|---|---|
| ③ prototype | [#132](https://github.com/moybyte-org/moybyte/issues/132) | System clipboard: copy/paste across apps (Writer / Sheets / code / Paint) 🟢 |
| ① idea | [#20](https://github.com/moybyte-org/moybyte/issues/20) | Add guided quest system for progressive creative-computer learning 🟢 `pending-decision` |
| ① idea | [#123](https://github.com/moybyte-org/moybyte/issues/123) | Cart gallery server: moderated index + hosting (OTA-manifest pattern) 🟢 |
| ① idea | [#126](https://github.com/moybyte-org/moybyte/issues/126) | On-device capture: P4 screenshots and video via the hardware H.264 encoder 🟢 |
| ① idea | [#127](https://github.com/moybyte-org/moybyte/issues/127) | Project backup / export / import — get kid projects off the device 🟢 |
| ① idea | [#128](https://github.com/moybyte-org/moybyte/issues/128) | On-device Help app: the cart API manual as a system app 🟢 |
| ① idea | [#129](https://github.com/moybyte-org/moybyte/issues/129) | First-boot experience (OOBE): setup + a 60-second first-make hook 🟢 |
| ① idea | [#136](https://github.com/moybyte-org/moybyte/issues/136) | Version time machine: kid-facing history browser over the op-history journal 🟢 |
| ① idea | [#138](https://github.com/moybyte-org/moybyte/issues/138) | Browser proxy server: fetch → simplify → MoyDoc transcoder 🟢 |
| ① idea | [#139](https://github.com/moybyte-org/moybyte/issues/139) | Device Browser app: MoyDoc renderer + navigation 🟢 |
| ① idea | [#142](https://github.com/moybyte-org/moybyte/issues/142) | Charm: the resident creature — a mascot that lives in the machine 🟢 |
| ① idea | [#143](https://github.com/moybyte-org/moybyte/issues/143) | Charm: friendly failure — every dead-end screen is a warm one 🟢 |
| ① idea | [#144](https://github.com/moybyte-org/moybyte/issues/144) | Charm: celebrations & milestones — confetti where it's earned 🟢 |
| ① idea | [#148](https://github.com/moybyte-org/moybyte/issues/148) | Charm: hidden depth — rare boots, Konami code, playable credits 🟢 |
| ① idea | [#195](https://github.com/moybyte-org/moybyte/issues/195) | Web: play and remix a gallery cart in the browser - the browser leg of cart sharing 🟢 |
| ① idea | [#272](https://github.com/moybyte-org/moybyte/issues/272) | Automated UI exploration: walk the UI tree's actions, check every screen, seeded monkey 🟢 |
| ② spec | [#212](https://github.com/moybyte-org/moybyte/issues/212) | Debug mode: breakpoints, live inspection, and a runaway-cart watchdog on one hook 🟡 |
| ① idea | [#70](https://github.com/moybyte-org/moybyte/issues/70) | Sound packs: recorded voice clips in numbered slots any cart can play (recorder cart + engine PCM voice) 🟡 |
| ① idea | [#125](https://github.com/moybyte-org/moybyte/issues/125) | Device: publish flow — upload your cart from the console 🟡 |
| ① idea | [#134](https://github.com/moybyte-org/moybyte/issues/134) | Online leaderboards for the seed carts 🟡 |
| ① idea | [#135](https://github.com/moybyte-org/moybyte/issues/135) | Localization: non-ASCII glyphs (Cyrillic/accented) + translatable shell strings 🟡 |
| ① idea | [#141](https://github.com/moybyte-org/moybyte/issues/141) | Charm: sound identity — boot chime + themeable system sound pack 🟡 |
| ① idea | [#145](https://github.com/moybyte-org/moybyte/issues/145) | Charm: time & seasons — the machine feels inhabited 🟡 |
| ① idea | [#146](https://github.com/moybyte-org/moybyte/issues/146) | Charm: microinteraction polish — press states, window-open, light as a voice 🟡 |
| ① idea | [#226](https://github.com/moybyte-org/moybyte/issues/226) | Seed carts and console features: 2048, Game Night, Piano, time-aware carts, idle screensaver, pin lab 🟡 |
| ① idea | [#242](https://github.com/moybyte-org/moybyte/issues/242) | Input conventions 🟡 |

---

## Living trackers (15)

_Persistent, continuously-updated issues — read these for current state rather than treating them as tasks to close._

- ⏳ [#58 Port firmware to ESP32-P4 (WIFI6-Touch-LCD-7B) — a second device backend, not a replacement](https://github.com/moybyte-org/moybyte/issues/58) — `p4`
- ⏳ [#66 Performance story log: bisects, A/Bs and deep dives behind docs/perf/ledger.md](https://github.com/moybyte-org/moybyte/issues/66) — `perf`
- ⏳ [#77 Performance: native-gap lever roadmap (frameskip / -Ofast / SRAM working set / moy_gfx IRAM / dual-core)](https://github.com/moybyte-org/moybyte/issues/77) — `perf`
- ⏳ [#88 [tracker] Authoring & editors — the Editor app and its tabs](https://github.com/moybyte-org/moybyte/issues/88) — `editor`
- ⏳ [#91 [tracker] Map editor — status & gaps](https://github.com/moybyte-org/moybyte/issues/91) — `editor`
- ⏳ [#92 [tracker] Music editor — status & gaps](https://github.com/moybyte-org/moybyte/issues/92) — `editor` `audio`
- ⏳ [#93 [tracker] Blocks editor & language — status & gaps](https://github.com/moybyte-org/moybyte/issues/93) — `blocks`
- ⏳ [#94 [tracker] Config editor ("Make it mine" cards) — status & gaps](https://github.com/moybyte-org/moybyte/issues/94) — `editor`
- ⏳ [#95 [tracker] Carts & runtimes — the .moy format, cart API, runtimes](https://github.com/moybyte-org/moybyte/issues/95) — `carts`
- ⏳ [#97 [tracker] Audio engine — sfx/music playback + samples](https://github.com/moybyte-org/moybyte/issues/97) — `audio`
- ⏳ [#98 [tracker] Input — keyboard / trackball / touch across form factors](https://github.com/moybyte-org/moybyte/issues/98) — `input`
- ⏳ [#99 [tracker] Multiplayer & sharing — local co-op + ESP-NOW](https://github.com/moybyte-org/moybyte/issues/99) — `multiplayer`
- ⏳ [#105 [tracker] Launcher & home — run-grid, Make tile, top bar, wallpaper](https://github.com/moybyte-org/moybyte/issues/105) — `launcher`
- ⏳ [#140 [tracker] Charm & personality — the OS as something kids love](https://github.com/moybyte-org/moybyte/issues/140) — `charm`
- ⏳ [#354 After v0.21: the order of work](https://github.com/moybyte-org/moybyte/issues/354) — `tooling`
