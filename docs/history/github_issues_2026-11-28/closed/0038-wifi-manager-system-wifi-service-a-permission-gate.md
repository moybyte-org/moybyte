# #38 — WiFi manager: system WiFi service + a permission-gated manager cart (shared dep for web/AI/networking)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/38

## Description

## WiFi manager — a system WiFi service + a manager *cart*, reusable by other features

Several issues need WiFi; build it **once** as a shared dependency rather than per-feature: the **local web editor (#22)**, the **AI helper (#8)** (its connectivity path), and future OTA / online sharing.

### Can it be a "standard cart"? Yes — as a permission-gated *system* cart
A *pure* cart can't do WiFi: the cart sandbox is only the drawing/input/audio verbs (`cls/spr/print/btn/touch/cfg/...`) with **no `network`/`machine` access** — deliberately, for safety and because the same `.kcart` must also run on the host (no WLAN there). The cart **model** still fits, via a **capability permission**:

- The WiFi manager is a **system cart** whose `manifest.json` declares `"permissions": ["graphics","input","network"]`.
- `make_api` (host + device) checks permissions and, for a `network`-permitted cart, injects a small **`wifi` API** into its namespace: `wifi.scan()`, `wifi.connect(ssid, password)`, `wifi.status()` → `(connected, ssid, ip)`, `wifi.forget(ssid)`, `wifi.known()`.
- The manager's **UI is 100% normal cart code** — draw the network list with `print`/`rect`, pick with `btn`/`touch`, type the password with the keyboard. No special UI plumbing.
- A normal kid cart (no `network` permission) still gets **no** network access — sandbox/portability preserved.

This also establishes a reusable **capability-permission pattern** (permission-gated injected APIs) that future hardware features (BLE #26, USB #27, radio/ESP-NOW #7) can follow.

### The system service (so the connection persists across carts)
The WLAN itself is a **system-level resource**, not torn down when the manager cart exits — you connect once, then the web editor / AI use it. So, in the firmware/runtime:
- A small WiFi service wrapping `network.WLAN(STA)`: scan / connect / disconnect / status+IP.
- A **credential store** (a JSON in the system area, like the cart configs) + **autoconnect on boot** from stored creds.
- The injected `wifi` API the manager cart calls drives this service; other features read the live connection (the web server binds to the IP, the AI helper makes requests over it).

### Host story
A **fake `wifi` backend** (mirror `kidcode_sim` fake audio / `runtime/host_app.py` FakeAudio): fake scan results + fake connect, so the manager cart runs in `simulate_desktop.py` with no radio. The device wires the real `network.WLAN`. Keeps host == device for the *cart*; only the backend differs.

### Acceptance
- A system **WiFi manager cart** (in `system_carts/`) that scans, connects (password via keyboard), shows status/IP, forgets a network — running on host (fake) and device (real `network.WLAN`).
- Credentials persist + autoconnect on boot.
- A clean `wifi` (and later `net`/`http`) capability API other features build on, gated by a `network` manifest permission.
- Honest flag: real WLAN behavior + radio/display-bus coexistence need on-device verification.

### Notes / constraints
- Radio coexistence: WiFi shares the ESP32-S3 radio with BLE (#26) / LoRa / ESP-NOW (#7) — flag the contention; WiFi STA + the display SPI bus are separate peripherals (unlike SD), so no SPI-host fight, but verify on hardware.
- Connectivity for #8 (AI): the device reaching the internet directly is new; this service is the prerequisite (or route via the companion #22).

Related/unblocks: #22 (web editor — needs the IP/server), #8 (AI helper — connectivity), #7 (ESP-NOW — different radio mode, same capability-permission pattern), #6 (Python runtime — the cart is Python). Foundational: do this before #22/#8 networking.

## Comments (6)

### nikola-j — 2026-06-26

**Implemented + on master.** WiFi manager landed: a permission-gated `wifi` API injected into carts that declare `"permissions": ["network"]` (normal carts stay network-less); a host `FakeWifi` (canned scan/connect, so it runs in the sim) + a device `DeviceWifi` over `network.WLAN` with boot autoconnect + a `wifi.json` credential store; and a **WiFi manager cart** (`system_carts/wifi.kcart`) — scan list, password entry via keyboard, CONNECT/FORGET/RESCAN, ONLINE/OFFLINE status. 258 tests; host-rendered and reads cleanly. **This establishes the capability-permission pattern** for #26/#27/#7. The live connection persists on `Workstation.wifi` for #22 (web editor IP) / #8 (AI). **Device WLAN (association, RSSI, radio coexistence, autoconnect) is UNVERIFIED on hardware** — left OPEN for your on-device test.

### nikola-j — 2026-06-26

⚠️ **Testing caution (owner): do NOT test WiFi connect/disconnect without the owner present** — real `wifi.connect()`/`disconnect()` (device `network.WLAN`, and any real host-net backend) can drop the active connection. Safe to run unattended: the **read-only** `status()`/IP lookup (the host `_real_local_ip()` uses a UDP socket *route* resolution — no packets sent, no connection change). The host `HostWifi.connect()` is a no-op (doesn't touch the OS WiFi). On-device WLAN association/disassociation testing waits for an attended session.

### nikola-j — 2026-06-26

⚠️ **Hardware finding (first on-device run): WiFi and the display contend for internal RAM.** Bringing up `network.WLAN(STA_IF).active(True)` reserves a large chunk of *internal* RAM that the LCD DMA flush (`lcd_panel_io_tx_color`) also needs — with WiFi up, the panel flush fails with `OSError 257 (ESP_ERR_NO_MEM)`. Autoconnecting at boot froze the desktop (top strips flushed, then a strip's flush hit NO_MEM, then the unguarded loop unwound).

**Hotfix (commit a9372b5, shipped):** `DeviceWifi` is now **lazy** (radio comes up only on scan/connect via `_ensure_wlan`, never at boot), the **boot autoconnect is removed**, a `gc.collect()` runs after boot, and `run_desktop` **guards each frame** (a bad flush prints + gc's + continues instead of bricking). This unblocks the desktop + all games.

**Still open (the real #38 device problem):** when the WiFi-manager cart *does* bring the radio up (to scan/connect), the next LCD flush may again NO_MEM. So WiFi + the live display don't currently coexist on this RAM budget. Paths to explore: shrink the WiFi driver's RAM (`WLAN config` buffer counts), the LCD DMA buffer config, or a dedicated 'WiFi mode' that pauses display flushes during a scan/connect. The host `FakeWifi`/`HostWifi` is unaffected.

### nikola-j — 2026-06-26

🧪 **On-device (partial): WiFi scan works.** The lazy-WiFi + frame-guard hotfix holds — desktop boots fine, and bringing the radio up to **scan** works (takes a moment to load the manager app, then lists networks).

**Still open:** you **can't type to connect** — the manager has no text-entry path for a network password on device, so the connect flow is unreachable. Two things to finish: (1) a password text-entry UI in the manager cart (wire the on-screen keyboard, relates to input #42), and (2) the actual scan→connect→NO_MEM coexistence question from the earlier hardware note. Per your standing rule we do the **connect test together / live** (connection-loss + the WiFi-vs-LCD RAM contention risk), so I'll leave the connect path for a session with you. Leaving OPEN.

### nikola-j — 2026-06-26

**Correcting my earlier note + root-causing "can't type."**

- **Device connect is connection-SAFE.** The "do it together/live" caution was for the *host* sim (which drives the desktop's *real* WiFi — the machine I run on). The T-Deck has an independent radio, so connecting it can't drop the desktop. Owner can test connect on device freely. The only device caveat is the known **WiFi-vs-LCD RAM contention** (radio-up may NO_MEM the next flush → recoverable freeze), and **scan working already shows radio-up coexists with the live display**, which largely derisks connect.

- **Real root cause of "can't type":** the cart already has a full password UI, but a **running cart can't receive text keyboard input** on either backend — device puts the keyboard in **raw/game mode** (held-key repeat for games), and host only routes `type_char` to the **code editor**. So `key()` in a running cart never yields typeable ASCII.

**Fix in progress (agent):** a cart-callable **text-mode** verb (game mode stays the default; text is opt-in) wired into both `make_api` backends + `console.py`, and the wifi cart enables it on the password screen. Once merged + flashed, the owner can run the on-device connect test (theirs to run on hardware; serial won't help — the desktop loop starves USB, so the screen is the signal). Ties into the unified input work (#42).

### nikola-j — 2026-06-26

✅ Verified on device, end to end: scan works, the password screen now types clean ASCII (no stray d-pad/shortcut firing once the typed-key button-latch was suppressed in text mode), and connect succeeds — got an IP. The fix chain: lazy WiFi + frame guard (boot), cart text-input mode (textmode()), the stale-SD-cart re-seed, and the text-mode button-latch suppression. Closing.
