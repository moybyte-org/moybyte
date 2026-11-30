# #26 — External Bluetooth (BLE) keyboard / mouse / joypad support

- **State:** OPEN
- **Labels:** area:input, maturity:prototype, area:p4, build:device
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/26

## Description

Let a kid pair external Bluetooth game controllers, a second device and a fuller mouse to the console, beside the built-in keyboard, trackball and touch. A BLE keyboard and a boot-protocol mouse already work. What remains is the mouse's other buttons and wheel, a gamepad, several devices at once, and a list of devices known to work. USB is separate: #83 (P4) and #27 (S3, closed hardware-gated).

**Landed:** BLE keyboard on every board; boot mouse (6ad897709), modifiers and wheel on the simulator and the page (84bdaae7e), encrypted-link-only reports (098cabbdb), the keyboard picked in Settings (69169dfe7). The central is native C (`native/moy_input/moy_hid.c`, `moy_ble_task.c`), not Python.

**What's left:**
- [ ] **The BLE mouse's right button, middle button and wheel** (also a #242 row). `ble_apply_mouse` in `native/moy_input/modmoy_input.c` reads only motion and the left button, and `moy_hid.c`'s mouse branch keeps three bytes (buttons, dx, dy) and drops the wheel byte. Acceptance: the same buttons and wheel as the simulator's and the page's mouse.
- [ ] **Gamepad.** No boot protocol exists for it, so parse the Report Map (0x2A4B) into `btn()`, later `btn(name, player)` slots (#65). `moy_hid.c` does not read the report map today; it ignores layouts it does not know. This is the hard part of the issue. Also #242's gamepad rows (L and R shoulders have no button in the table).
- [ ] **Several devices at once.** The stack allows it, the code does not: the machine is one keyboard plus its boot mouse. First verify two BLE peripherals connected at once, through the C6's factory ESP-Hosted firmware on the P4s, which has its own controller-side connection limit that nothing here has driven past one link. Do that before designing the refactor. Then give each link its own state and route reports per connection. Expect throughput work, not just a refactor: three devices at 7.5-15 ms intervals sharing the SDIO transport with WiFi is a different regime from one keyboard. Today `CONFIG_BT_NIMBLE_MAX_CONNECTIONS` is 4 on the P4s (kept on purpose: a second keyboard is the only local-2P path that board has, #65 Phase 1) and 1 on the T-Deck and the Guition S3; `MAX_BONDS` is 2 on those two and keyboard + mouse + gamepad needs 3.
- [ ] **A known-working device list.** Both radios are BLE-only, so Bluetooth Classic gear (many cheap keyboards, DualShock, DualSense) never appears in a scan; Apple Magic Keyboard, "BLE" travel keyboards and Xbox controllers over BLE do. Ship a short list of what was tried, gamepads first, since they are the most caveated. Bluetooth audio is impossible on these radios (A2DP is Classic, and MicroPython exposes no LE Audio).
- [ ] **Decide which transport carries the mouse and gamepad.** For several devices, USB (#83) is likely better: a hub gives keyboard, mouse and pad with no radio contention, and Classic-only pads work through their dongles. BLE's advantage is that it already works. Settle this before writing descriptor parsing twice.

## Comments (6)

### nikola-j — 2026-06-26

**Blocked — why:** needs a **BLE-HID host** stack in the firmware. The ESP32-S3 *has* BLE, so this is firmware-gated, not hardware-gated: the current `lvgl_micropython` build doesn't expose a BLE-HID-host API, and it shares the radio with LoRa/ESP-NOW (#7). **Unblocks when:** a BLE-HID-host integration is added to the native build (non-trivial C work). More feasible than #27 since no new hardware is required.

### nikola-j — 2026-07-27

**Body rewritten to as-built reality (2026-07-27), and unblocked.**

Triggered by a question about running several Bluetooth devices at once. Three things the old body got wrong:

1. **The blocking reason no longer holds — and was never quite right.** The 2026-06-26 comment said the build doesn't expose a BLE-HID-host API and that non-trivial native C work was needed to unblock. In fact `modbluetooth_nimble.c.obj` is in the shipped **T-Deck** build too, with `MICROPY_PY_BLUETOOTH_ENABLE_CENTRAL_MODE` + `..._PAIRING_BONDING` on and `CONFIG_BT_NIMBLE_MAX_CONNECTIONS=4`. And the P4 keyboard that shipped 2026-07-13/14 is **pure MicroPython** — `moy_ble_hid` is a latency optimization, not the protocol path. Dropped `status:blocked`; bumped `maturity:idea` → `maturity:prototype`; added `area:p4`.
2. **It read as though nothing existed.** Keyboard-on-P4 is on glass and in Settings, with two hardware-learned sdkconfig settings behind it (ACL pool 24→64, host task stack 6144→12288 — both provoked by *one* keyboard).
3. **Multiple devices was never analysed.** Now scoped: the stack allows 4 connections, our code allows 1, in three specific places (scalar `self._conn` + object-global state machine; `static uint16_t s_conn` with no `conn` field on the queue entry; boot-keyboard-only report decode). `MAX_BONDS=3` is the sharp edge for exactly keyboard+mouse+gamepad.

Also recorded two verdicts worth not re-deriving:

- **Bluetooth speakers are permanently impossible on both boards** — A2DP is Classic BR/EDR, both radios are BLE-only, and MicroPython exposes no LE-Audio isochronous API. Different hardware, not more firmware.
- **The C6's controller-side connection limit is untested.** Connecting two cheap BLE peripherals at once is the cheapest experiment and gates the whole refactor — do that before designing anything.

Left open as a judgment call for @nikola-j: the keyboard leg is genuinely finished while mouse/gamepad haven't started, so this could reasonably be **split** — close #26 as keyboard-done and open a narrower "BLE mouse + gamepad + multi-device" issue. Kept as one issue for now since the multi-conn refactor is shared.

### nikola-j — 2026-08-21

## T-Deck: BLE is live now, and here is what it costs — measured on glass 2026-08-21

Two things changed on the T-Deck that this issue's status section predates, and then the memory question got measured rather than estimated.

### The status line "Not done: … anything on the T-Deck" is now stale

- `20424d7` **stages `ble_keyboard.py` on the T-Deck** (its `board.toml`).
- `ef7c915` **polls it from the frame loop and starts it** from the Settings → Bluetooth row.

So the S3 can pair a BLE HID keyboard today. What has *not* happened is any on-glass pairing test with a real keyboard on that board — the input path was verified with an injected HID report, not a radio.

### The measured cost (T-Deck, firmware built from `dev` @ `ef7c915`)

Internal-SRAM regions only — `esp32.idf_heap_info(esp32.HEAP_DATA)` filtered to regions under 1 MB, so PSRAM is excluded. Read over the dev channel.

| state | total internal free | main region free |
|---|---|---|
| fresh boot, BLE off, WiFi off | 100,315 | 60,564 |
| Brick Siege running, BLE off, WiFi off | 79,855 | 40,104 |
| + WiFi `active(True)` | 79,711 | 39,960 |
| + BLE `active(True)` | **28,031** | **18,199** |

**The cart kept running throughout** — 743 frames advanced over the following 10 s, `cart_error: null`. So a cart, WiFi and BLE coexist on this board with ~18 KB still free in the main region.

Three facts worth carrying forward:

- **BLE is the expensive one, not the pair.** WiFi cost ~150 bytes of internal SRAM here, because `CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP=y` puts it in PSRAM. BLE cost **~51.7 KB total internal**, of which **~21.8 KB comes out of the main region** — and main-region free is the number that decides whether a cart can start, so the two figures are not interchangeable. BLE also costs more internal SRAM than running the cart does (~20.5 KB).
- **BLE is not auto-started at boot.** A fresh boot reports `BLE active= False`; it activates only when someone opens the Settings Bluetooth picker.
- These numbers are **post-`082fb9e`** (the NimBLE right-sizing). They supersede the pre-right-sizing figure that `sdkconfig.board` used to carry, which claimed cart + BLE + WiFi "would fail outright" — it does not.

They live here rather than in `sdkconfig.board` because per-board numbers belong in an issue, not scattered in the tree.

### Open risk: `082fb9e` cut the exact buffer this issue says not to regress

This issue records, as hardware-learned on the P4:

> `CONFIG_BT_NIMBLE_TRANSPORT_ACL_FROM_LL_COUNT=64` — the upstream 24-buffer pool exhausted during **a single keyboard's** autorepeat while a synchronous MicroPython BLE IRQ waited behind a long render, dropping reports.

`082fb9e` sets `CONFIG_BT_NIMBLE_ACL_BUF_COUNT=8` (from 24) on **both S3 boards**. That commit verified free SRAM and WiFi throughput — **not** autorepeat under render load. And the P4's softening factor does not exist on the S3: `moy_ble_hid`, the native queue that copies notifications on the NimBLE host task before Python IRQ dispatch, is P4-local and is not in `native/`.

This matters most on the **Guition**, where a paired BLE keyboard's hold-BACKSPACE is the *only* way out of a fullscreen game (the touch exit gesture was declined, #202) — a dropped report there is a kid stuck in a cart.

Cheapest experiment, and it needs no new code: pair a real BLE keyboard to an S3 board, start the heaviest cart in the roster, and hold a direction key through its slowest frames. Watch for `vhci_drv: Rx: alloc_acl_from_ll failed`.

### Still not done

Mouse, gamepad, more than one device at a time, and a real on-glass pairing test on either S3 board.

### nikola-j — 2026-08-21

## The S3 ACL-buffer concern is closed — owner-verified on the Guition (2026-08-22)

In [my previous comment](#) I flagged that `082fb9e` set `CONFIG_BT_NIMBLE_ACL_BUF_COUNT=8` on both S3 boards, against this issue's recorded P4 finding that the 24-buffer pool *exhausted during a single keyboard's autorepeat behind a long render* — and that it mattered most on the Guition, where a paired keyboard's hold-BACKSPACE is the only exit from a fullscreen game.

**Tested on the board: BLE and Brick Siege both behave.** The right-sized pool is fine on this hardware. No change needed, and the concern should not be re-raised from the sdkconfig diff alone.

Worth keeping in mind if the picture changes: the P4's softening factor — `moy_ble_hid`, the native queue that copies HID notifications on the NimBLE host task before Python IRQ dispatch — is still P4-local and not in `native/`, so the S3 boards are relying on the smaller pool being genuinely sufficient rather than on a queue absorbing the burst.

The T-Deck heap numbers in the comment above stand as measured.

### nikola-j — 2026-08-22

## A paired BLE keyboard can be PLAYER TWO now (2026-08-22, #65 Phase 1)

The source model built here turned out to be the whole of local multiplayer, with
nothing else added: a source carries a player, two sources disagreeing IS
multiplayer, so `players()` reports 2 and every cart offering a 2P mode finds it
— no transport, no session, no netcode.

Settings → **2 PLAYERS** assigns `ble_keyboard`'s source to player 1. It is
capability-gated on `ws.second_keyboard()`, which is non-None only where a board
ALREADY has a keyboard of its own — the T-Deck, whose BLE keyboard sits alongside
the physical C3. On the touch-only boards the BLE keyboard *is* `ws.keyboard`, so
handing it to player two would strand player one; the setting refuses there rather
than reporting ON with nothing able to produce the second player's buttons.

Two behaviours added to the driver, both pinned by tests:

- `set_player(slot)` stores an **intent**, not a latch. An unconnected keyboard
  does not hold a player slot — otherwise a cart fields a second character nobody
  can move. `poll()` resolves the intent against the live connection every frame,
  so pairing and walking away both just work.
- It is a **no-op until the console asks**. Managing the slot unconditionally
  would stomp a direct `src.player = n` on every poll, and that assignment is the
  documented one-attribute way to make this keyboard a player — it is what
  `tests/test_input_sources.py` uses.

For the record, the alternative was built and reverted the same day: splitting the
T-Deck's own keyboard between two kids (W A S D + SPACE against I J K L + ENTER,
decoded from the raw matrix) works, and that thumb keyboard is far too small for
two people to share. The second keyboard is the answer.

### nikola-j — 2026-09-29

## The Studio design now depends on the mouse leg (2026-09-29)

`docs/studio_2026-09.md` (DRAFT) turns the Editor's tabs into panels you split and dock inside one window on the windowed tier. Every panel's minimum size is the T-Deck's (320×222), and a pane at that size draws at the T-Deck's chrome scale. On P4 glass that puts its tap targets below #203's `MIN_TAP_MM`. The owner accepted that on the grounds that development on the big boards is done with a pointer and a keyboard (its §4.3, decision S6).

So on the P4 boards a pointer device is what makes the Studio's small panes usable, and the doc makes it the gate for calling the Studio done on P4 glass. Host and the browser already have one.

Nothing here changes this issue's scope or order: the mouse leg is still the "multi-connection refactor + boot-protocol decode" row above, with the two-peripherals-at-once experiment first. The body's open question still stands too: whether BLE or #83's USB host should carry the mouse. The Studio only needs *a* pointer on the P4.

---
_Generated by [Claude Code](https://claude.ai/code)_
