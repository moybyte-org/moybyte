# #41 — Form factor: displayless ESP32 dongle — phone as screen (USB-NCM/WiFi) + ESP-NOW co-op

- **State:** CLOSED
- **Labels:** area:multiplayer, maturity:idea, area:hardware, status:pending-decision, build:device
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-11-24
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/41

## Description

## Form factor: displayless ESP32 "dongle" — phone as screen, ESP-NOW for co-op

A second hardware form factor alongside the standalone handheld: a **screenless ESP32** that uses the **phone as its display + input**, with **ESP-NOW** linking two ESPs for local multiplayer. The kid plugs an ESP into their phone (or a power bank), opens the KidCode experience on the phone, and — if a friend has another ESP — they play together peer-to-peer.

### Why this is compelling
- **It sidesteps the entire on-device perf/memory war.** Everything that bites the handheld is the *display*: the LCD DMA bounce, the 153 KB framebuffer, the NO_MEM, the flush FPS ceiling, the WiFi⇄display internal-RAM fight (#40). **Remove the screen and all of it disappears** — the phone's GPU renders at the phone's resolution + refresh.
- **The #22 cutoff-2 backend is the enabler.** The device runs the `Workstation` with a `CommandCanvas` that *records* draw calls and streams them — it never rasterizes a framebuffer. That's *lighter* than the on-device `DeviceCanvas` (no compositor, no flush).
- **Cheap + rugged.** No screen, no keyboard, no trackball (the phone is all I/O) → ~$5–10 of hardware, nothing to crack.
- **Multiplayer-native.** Two dongles sync game state over ESP-NOW; each serves its own phone. Brick Siege (#35) already has a multiplayer-ready player structure.

### Topology
```
Phone A ──(USB or WiFi)──► ESP32 A ──ESP-NOW──► ESP32 B ◄──(USB or WiFi)── Phone B
            web console            game-state sync          web console
```
Note: a phone **cannot** speak ESP-NOW (ESP-proprietary). Phone↔ESP is USB or WiFi; ESP↔ESP is ESP-NOW (#7).

### Phone ↔ ESP transport (the real decision)
| Transport | Works on | App? | Notes |
|---|---|---|---|
| **WiFi** (ESP runs an AP; phone joins, opens browser) | **all phones** | no | Universal baseline. But WiFi-AP + ESP-NOW share one radio (same channel, bandwidth contention). USB used only for power. |
| **USB-Ethernet (CDC-NCM/ECM)** ⭐ | **Android + USB-C iOS (15+)** | no (browser) | The ESP presents as a standard USB network adapter → phone gets an IP over the cable → browser hits the ESP's local IP. **No WiFi, no MFi.** Frees the radio entirely for ESP-NOW. *This is the recommended primary.* |
| **WebUSB / USB-serial** | **Android only** | WebUSB=no / serial=app | No-firmware-network shortcut (stream the draw protocol over CDC-serial). iOS has no WebUSB. |
| **MFi (External Accessory)** | iOS (any) | yes | The DJI route: Apple auth chip + license for *raw* wired comms. **Rejected** — heavyweight, and USB-NCM gets us iOS over USB without it. |

**Key correction vs first analysis:** iOS only blocks *raw* USB (WebUSB, arbitrary serial/bulk → needs MFi). **Standard USB classes work without MFi**, and a USB-C iPhone/iPad supports **USB-Ethernet** — and an iOS app/Safari can absolutely reach a local IP over a USB-Ethernet interface (with the iOS "Local Network" permission for apps). So **USB-NCM is universal across modern phones**, not Android-only.

### Caveats / unknowns
- **USB-NCM firmware work:** TinyUSB-net on the ESP32-S3 (ESP-IDF supports it; **not** in default MicroPython) — real C work; iOS can be picky about USB descriptors → expect tuning.
- **USB-C iPhones only** (15+); Lightning iPhones (≤14) fall back to WiFi (or MFi, which we reject).
- **ESP-NOW ⇄ WiFi coexistence** only matters in the WiFi-transport case (same channel). USB transport avoids it.
- **Latency:** WiFi/USB draw-command streaming is fine for casual/turn-based; the ESP-NOW peer hop is low-latency for sync; twitch-perfect needs care.
- **Product identity:** needs a phone → less "magical standalone" for a 5-year-old, but far cheaper + multiplayer-first. Best as a *second SKU*, not a replacement for the handheld.

### What it needs (no build now — design/exploration; we're in perf-freeze)
1. **Device port of #22** — on-device `CommandCanvas` + a transport server (HTTP over WiFi, and/or HTTP over USB-NCM).
2. **#7 ESP-NOW** — the peer-to-peer game-state transport.
3. **USB-NCM** — TinyUSB-net on the S3 (the firmware lift) if we go USB-primary.

### Recommendation
Pursue **USB-NCM as the primary transport** (universal across modern phones, no app, no WiFi setup, frees the radio for ESP-NOW), with **WiFi as the fallback** for older phones / zero-firmware-effort, **WebUSB** as an Android-only no-firmware shortcut, and **MFi explicitly off the table**.

Related: #22 (web canvas backend — the display path), #7 (ESP-NOW co-op), #12 (P4 hardware — more RAM if a display is kept), #38/#40 (the display memory problems this form factor avoids), #35 (multiplayer-ready cart).

## Comments (9)

### nikola-j — 2026-06-26

Gating input work tracked in #42 — without on-screen touch controls (a virtual d-pad/A-B fed into `btn`), a phone in the web view can only play `touch`-native carts; most carts use `btn`. That issue covers the virtual gamepad + phone soft-keyboard + a unified input model across T-Deck / browser / phone.

### nikola-j — 2026-06-29

## Plan: serve the web console *from the device* (phone-as-screen)

Now that the **host** web console is solid — draw-command streaming + input forwarding + **browser audio** (the engine's finished PCM streamed on `/frame`, landed in `ada36b7`, #22) — here's the concrete path to serve that **same view off the ESP32**, so a phone is the screen.

### Core realization
The **browser side is backend-agnostic and already done.** `tools/web_console.html` (the replayer), the `/frame` · `/assets` · `/input` protocol, and the Web Audio PCM player don't care whether the server is the PC or the ESP32. So this is **not a rewrite — it's porting the small server to MicroPython.** The console itself (`runtime/console.py` `Workstation`) is *already* the shared code the device freezes and runs.

### Decisions (recorded)
- **Transport: STA-first** — the device joins the home WiFi and the phone hits its LAN IP, reusing the OTA WiFi path (`kc_ota` already does WiFi STA + raw `socket`), so it's the least new code. **AP mode** (device is its own `KidCode-xxxx` hotspot, zero network setup — the true standalone dongle) is a later upgrade.
- **Headless-first** — no local panel; the phone *is* the display.

### The three new device-side pieces
1. **Recording canvas (MicroPython)** — mirror `tools/command_canvas.py`: instead of rasterizing to RGB565, record `cls/pix/line/rect/rectb/circ/circb/spr/map/print` as the same JSON commands. Injected as the console's canvas (the console is backend-agnostic). It's **lighter than `DeviceCanvas`** — no compositor, no 153 KB framebuffer, no flush.
2. **Tiny HTTP server over `socket`** — serve `/` (the HTML, frozen into firmware), `/assets`, `/frame` (cmds + PCM), `/input`. **Polled *between* console frames** — the loop is single-threaded and serving mid-flush hangs the board, so the discipline is `accept → answer → step one frame`, exactly the existing SD-between-frames rule. The OTA downloader already proves raw sockets work on-device.
3. **WiFi STA bring-up + a `RUN_WEB` boot mode** — connect via the injected wifi service, print the device IP to serial, build the `Workstation` with the recording canvas, and **skip `init_display()`** entirely.

### The key win, and the one gotcha
- **Headless removes the #38/#40 RAM war.** The WLAN stack and the LCD framebuffer both fight for scarce internal RAM. With no panel there's **no framebuffer / compositor / DMA**, so the conflict disappears and WiFi has room. This is why screenless is the clean first version.
- **Panel + web *simultaneously*** is the hard case (that's exactly where #38/#40 bite). Defer.

### Audio — essentially free
The device `AudioEngine` renders the same PCM the host does. The host pattern (just landed, #22): `FakeAudio.take_pcm()` hands off the last mixed block → base64 on `/frame` → Web Audio buffer-queue in the browser. The device just needs the same `take_pcm()` hook on its audio backend (`kid_runtime`), then the identical browser player handles it. sfx + beep + music all come for free (one mixed stream).

### Phased checklist

**Phase 1 — host-buildable + spike-tested (no hardware needed):**
- [ ] `modules/` recording canvas (MicroPython), API-parallel to `DeviceCanvas` + `tools/command_canvas.py`.
- [ ] `modules/` minimal socket HTTP server: parse request line + headers, route `/ /assets /frame /input`, non-blocking accept; designed to be pumped once per loop iteration.
- [ ] device `/assets` generator (KID64 palette, petme128 glyphs, open-cart sheet) — mirror `web_console.font_glyphs`/`sheet_json`.
- [ ] freeze `web_console.html` into the firmware and serve it at `/`.
- [ ] `take_pcm()` on the device audio backend; stream it on `/frame`.
- [ ] `RUN_WEB` boot-mode skeleton in `kidcode_shell` (build `Workstation` with the recording canvas; **no `init_display`**).
- [ ] spike tests (grep frozen source + host unit tests of the canvas + the request router).

**Phase 2 — on-hardware (flash + test):**
- [ ] WiFi STA connect via the existing wifi service; print the IP on boot.
- [ ] serve-between-frames loop; confirm **no mid-flush hang**; measure fps over LAN.
- [ ] open the device IP from a phone browser → confirm draw + input + audio.
- [ ] confirm RAM headroom with the panel off.

**Phase 3 — upgrades (later):**
- [ ] **AP mode** (`KidCode-xxxx` hotspot) for zero-setup standalone use.
- [ ] **USB-NCM** transport (frees the radio for ESP-NOW; no WiFi setup) — TinyUSB-net C work.
- [ ] **panel + web at once** (the #38/#40 RAM coexistence).
- [ ] **ESP-NOW two-dongle co-op** (#7) — the multiplayer half of this form factor.

### Reuse / refs
- Port-from: `tools/web_console.py` + `tools/web_console.html` + `tools/command_canvas.py`.
- Browser-audio pattern to mirror: `ada36b7` (#22).
- Gated on **#38** (WiFi manager). Co-op half is **#7** (ESP-NOW). This is the server side of the **#22** device-port follow-up.

### nikola-j — 2026-07-02

Zero tier shipped as a **working port** — `firmware/seeed_xiao_esp32s3_zero/` (commit 0670c37).

A Seeed **XIAO ESP32-S3** runs the console **headless**, streaming draw-commands to a phone browser over the existing web-view infra (`web_view` + `moy_webserver`, unchanged) — the "phone is the screen / browser is the GPU" model this issue proposed. Stock MicroPython + pushed pure-Python (no ESP-IDF build); the only new code is a null recording canvas (`TeeCanvas` over `_NullCanvas`, atlas form) that records instead of rasterizing.

**WiFi provisioning:** hosts an AP by default → the built-in WiFi cart saves a network to a flash `moy_carts` store → joins **STA** on reboot (mDNS `moybyte.local` for headless discovery). STA vs SoftAP turned out to matter a lot: on SoftAP the ESP32's weak throughput caused periodic multi-second send-stalls that tripped the WS idle-reaper (browser reconnects); joining a router (STA) eliminated the disconnects. Hardware-verified: launcher/editors/carts stream ~30fps on a phone.

Still open under this umbrella: **USB-NCM** (wired phone tether) and **ESP-NOW co-op** (tracked in #65). The WiFi web-view path is done.

### nikola-j — 2026-08-12

**The Zero survives the streaming sunset — re-based on the wasm head (owner call, 2026-08-12).**

The 2026-08 sunset (moycore plan §3.2, #192) deleted the draw-command stream this port's "browser is the GPU" model stood on. The owner's re-framing keeps the Zero by inverting it: **the browser now runs the whole console** (the wasm head, `firmware/web_runner` — everything the stream did, without the fps ceiling or the cache-agreement defect class), and the Zero contributes what a browser can't:

1. **The pocketable cart store** — the natural first host of the §3.4 sync RPC: carts on the Zero's flash, behind the surviving `moy_webserver` transport core (stripped to socket/HTTP/WS with `handle_http`/`on_text`/`send_text` seams for exactly this), pulled/pushed by any browser running the wasm head.
2. **Physical I/O** — GPIO/motor verbs for carts over the same channel: the parked #9 pull now has its consumer.
3. Plausibly **serving the wasm bundle itself** over its SoftAP (M0 SoftAP already works; `dist/` is ~1.2MB ≈ a one-time ~10s load at measured S3 WiFi rates, then browser-cached) — a self-contained console-in-your-pocket with no infrastructure.

Nothing rebuilt yet: the port's streaming code is dead with the stream (`06506ab`), the tree is untouched, and the rebuild rides the §3.4 sync track on its own schedule. Direction recorded in the plan §3.2 + this port's README.

### nikola-j — 2026-08-25

**The Zero is re-provisioned — as the §3.4 sync RPC's first host, exactly the 2026-08-12 re-framing** (branch `wasm-sync`, commit `782fa86`). Fresh `firmware/seeed_xiao_esp32s3_zero/`: stock MicroPython v1.28 (`ESP32_GENERIC_S3-SPIRAM_OCT`) + `provision.sh` pushing six shared modules, the gzipped wasm bundle, seed carts and a wifi.json — no ESP-IDF build, the port's founding arrangement. `zero_host.py` joins STA WiFi (mDNS `moybyte-zero.local`) and runs the SAME `moy_webhost.WebHost` the console boards inject, in a bare poll loop.

Verified end-to-end with real headless Chrome on 2026-08-25: the browser loaded the whole console **from the XIAO's flash**, a cart created through the real UI (Make → +New) landed back on that flash over `POST /sync` within a second of its commit, and is served to the next visit. Console in your pocket; the screen is whatever browser is nearby.

New flash fact for the README/memory: `esptool --after watchdog_reset` exits the ROM loader cleanly on this board — the old "only a physical replug exits ROM mode" note was about `hard_reset`, which indeed does nothing. `machine.bootloader()` remains the safe way IN.

Still deliberately absent, each recorded in the board README: a consent gate on /sync (a headless board can't show a PIN — the pairing story is this issue's), the #9 GPIO verbs (their host now exists), SoftAP self-serving, and any frozen image.

### nikola-j — 2026-08-25

**Milestone shipped: the Zero is the 3.4 sync RPC's first host** (branch `wasm-sync`, merged to `dev`) — the re-based direction from 2026-08-12, now real.

`firmware/seeed_xiao_esp32s3_zero/`: stock MicroPython v1.28 + `provision.sh`-pushed files (no ESP-IDF build). It runs the same `moy_webhost`/`moy_sync` the console boards do, serving the wasm console from its flash and applying `POST /sync` write-backs onto its own store. Verified on the XIAO's own hardware: a cart authored in the browser round-trips onto its flash, board-era commits journal there, and it holds the full seed roster. It also grew a **first-run SoftAP setup** (name + pin + WiFi picker at 192.168.4.1) and mints a pairing pin, so a screenless board is configurable with no cable.

Plus the **#9 GPIO verb slice** (physical I/O the browser can't do) — see that issue.

Still open under this umbrella (unchanged): USB-NCM tether, phone-as-screen input polish, and the ESP-NOW two-dongle co-op (#65). The pocketable-store half of the vision is done.

### nikola-j — 2026-10-03

Closing as superseded. The phone-as-screen streaming design died with the 2026-08 streaming sunset (dd40874d). The board this issue imagined was re-based as the headless cart-store host on the XIAO ESP32-S3 Zero (c45a2dab; `firmware/seeed_xiao_esp32s3_zero/README.md`, `modules/zero_host.py`). Its `board.toml` takes no `moy_espnow`, because there is no second console to pair with.

USB-NCM and the two-dongle ESP-NOW co-op were never built. Phones as controllers stays on #99's wishlist.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-11-03

The Zero's headroom floor is dropped as of 2026-11-03 (owner): `headroom_floor_kib = 0` (8c2a60433), so only the slot-fit guard (#168) still applies. The OS work (#246) took the image under the 200 KiB floor in consecutive steps. The direction from here is a Zero with an SD card, or a Zero without OTA.

### jovan-vuceljic — 2026-11-24

Measurements behind the no-PSRAM sizes in #274, moved here from the code comments (ESP32-C3, no PSRAM; the comments in the code now point here).

**Shell runner stack, `MOY_SH_RUN_STACK` 12 KB** (`native/moy_kernel/moy_tasks.h`). It is the SSH face task's size on the C3 (`FACE_STACK`, `native/moy_tty/moy_tty_sys.c`). A face running the same shell peaked at about 5 KB of its stack (spare C3, SSH measurement build, 2026-11-16).

**Session arena, `MOY_SH_ARENA` 12 KB** (`native/moy_sh/moy_sh_board.h`). It is the SSH face's arena size there (`ARENA`, `native/moy_tty/moy_tty_sh.c`). The face's arena peaked at 4.2 KB (2026-11-16). The board's 128 KB arena cannot be had: the internal heap's largest free block at rest was about 100–112 KB (moyterm and C3 Zero builds, 2026-11-21), so a serial session failed with "no session".

**With an SSH session open on the C3 Zero** (WiFi up, webhost serving, stock heap growth, 2026-11-24):
- `ssh host CMD`: about 17 KB of internal heap free.
- Interactive session with the 2 KB Dropbear receive window: about 13 KB free. With the 8 KB window (dev's own image, febdfef23), it ended at the first key with `m_malloc failed`.
- SFTP with 4 KB requests: `m_malloc failed`, even with no shell open, so it stays refused.
- `edit`, `vi` and `top` find no room beside a session (#276).
- With `MOYBYTE_GC_GROW_MAX` at 16 KB, the boot's release fetch raised `MemoryError`; declined (`firmware/esp32c3_zero/build.sh`).
