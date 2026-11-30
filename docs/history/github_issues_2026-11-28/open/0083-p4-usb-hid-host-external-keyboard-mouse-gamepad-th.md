# #83 — P4: USB-HID host — external keyboard / mouse / gamepad (the desktop board has no built-in input)

- **State:** OPEN
- **Labels:** maturity:idea, area:input, area:p4, build:device
- **Author:** nikola-j
- **Created:** 2026-07-12
- **Updated:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/83

## Description

The P4 desktop has no built-in keyboard or trackball, so the Editor is barely usable on glass and couch co-op (#65 Phase 1) has no controllers. The USB host driver and its device API landed; the console does not yet take its own input from a USB device.

**Landed:** the `usb` device API: the P4s' OTG host, HID boot keyboard and mouse, CDC and MIDI, for one process (cce0e58f2). A report reaches only that API's holder.

**What's left:**
- [ ] **Route a USB keyboard and mouse into the console's own input** (the shared input model, #42). Keyboard: the same key events the T-Deck keyboard produces (code-editor typing, hold-to-move). Mouse: the pointer (`WindowedWM` already runs a cursor). The source goes in the input table beside the BLE one (`native/moy_input/`).
- [ ] **Gamepad.** `btn()`, later `btn(name, player)` slots (#65). It needs the HID report descriptor parsed, the same work as BLE's gamepad leg in #26; settle which transport carries it before building it twice.
- [ ] **An on-glass check with a real device.** The driver was tested on a stand-in bus only (`tests/test_dev_usb.py`). Confirm which connector reaches the P4's HS OTG and that host-mode VBUS is available on the Waveshare 7B.

Acceptance, on glass: type in the code editor with a USB keyboard; drag and resize windows with a USB mouse; play a seed cart with a gamepad.

Refs: #58, #27, #26, #65, #42.

## Comments (2)

### nikola-j — 2026-07-27

**Cross-ref from #26 (BLE input), 2026-07-27** — for the *multi-device* case specifically, USB may be the better carrier, so the two issues should probably not both build report-descriptor parsing.

What #26's analysis found on the BLE side:

- The stack allows 4 simultaneous connections (`CONFIG_BT_NIMBLE_MAX_CONNECTIONS=4`), but our code is single-connection in three places, and `CONFIG_BT_NIMBLE_MAX_BONDS=3` leaves zero headroom past keyboard+mouse+gamepad.
- The C6's controller-side connection limit is **untested** — nothing has ever driven more than one link through the hosted transport.
- Throughput is the real concern: the ACL pool (24→64) and NimBLE host task stack (6144→12288) both had to be raised past upstream defaults to survive a **single** keyboard's autorepeat behind a long render. Three devices at 7.5–15ms intervals sharing SDIO with WiFi is a different regime.
- Classic-only controllers (DualShock/DualSense) can never pair over BLE — but they work over USB via their own dongles.

So USB-HID host trades "needs a native `usb_host` driver" for no radio contention, no descriptor-scan flakiness, and broader controller support. BLE trades the opposite: already works, no new hardware. Worth an explicit call on which one owns the mouse/gamepad legs before either builds Report Map (0x2A4B) parsing.

### nikola-j — 2026-11-04

The `usb` device API is on dev (92168f028, P2.3). It runs ESP-IDF's USB Host Library on both P4s' OTG port and drives HID boot keyboards and mice (other HID devices report their latest report), CDC-ACM serial, and USB-MIDI, for one process. Not built yet: routing a USB keyboard or mouse into the console's own input, which is what this issue asks for. No device has been plugged in on glass yet.
