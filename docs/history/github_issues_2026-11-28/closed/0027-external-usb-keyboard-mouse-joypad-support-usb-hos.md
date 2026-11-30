# #27 — External USB keyboard / mouse / joypad support (USB-host, hardware-gated)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-29
- **Closed:** 2026-06-29
- **URL:** https://github.com/moybyte-org/moybyte/issues/27

## Description

## Goal

Let a kid plug in a **USB keyboard, mouse, and/or game controller** (wired, or a USB dongle for a wireless one). A real keyboard hugely improves the on-device code editor.

This issue covers the **USB** path only. Bluetooth is tracked separately and is the more feasible of the two — see #26. **USB is hardware-gated on the T-Deck Plus and may not be practical without modifications; this issue is partly to confirm whether it's viable at all.**

## How this connects to the ESP (research)

The T-Deck Plus is an **ESP32-S3**, which *does* have a hardware **USB-OTG controller** (full-speed), and ESP-IDF ships a **USB Host HID class driver example** that scans for and reads keyboards/mice (boot protocol). So in the abstract, USB-host HID is supported by the silicon. The problems are board- and stack-specific:

1. **VBUS power (the big one — this is "USB is hard").** A USB *host* must **supply 5V** to the attached device. The T-Deck's USB-C is wired for power **input** (charging/serial), not output, so there's no VBUS source for a downstream device. Realistically needs an external 5V source / powered OTG adapter / hardware mod. **This likely gates the whole feature.**
2. **Shared PHY.** On the S3, the **USB-OTG** and **USB-Serial-JTAG** controllers **share a single PHY — only one works at a time.** Putting OTG into host mode means losing the USB-Serial-JTAG console/`esptool` path on the only USB port (we already live with limited serial during the native-takeover loop — this would remove it entirely while a device is attached).
3. **No MicroPython USB-host API.** MicroPython exposes `machine.USBDevice` (device mode) but **not host mode**. A USB HID host would require a **native C module** wrapping ESP-IDF `usb_host` + the HID host driver — same pattern as our existing `native/kc_gfx` / `kc_sd` modules. Non-trivial.
4. **Gamepads.** The USB Host HID *boot protocol* only covers keyboard + mouse. USB gamepads need full **report-descriptor parsing** (descriptors vary by device), so joypad support is extra work on top.

## Open question to resolve first

**Is USB host even feasible on this board without soldering?** Before committing to the native module, test whether a powered USB-OTG adapter can present a keyboard to the S3 while the panel + SD (shared SPI) stay alive. If VBUS can't be sourced cleanly, this stays parked and Bluetooth becomes the recommended path.

## Scope / acceptance

- [ ] Spike: confirm VBUS/OTG wiring — can a USB keyboard enumerate on the T-Deck Plus at all (with/without a powered adapter)?
- [ ] Confirm the shared-PHY tradeoff is acceptable (serial console lost while a USB device is attached).
- [ ] If viable: native `kc_usbhid` module (ESP-IDF `usb_host` + HID host), mirroring `kc_gfx`/`kc_sd`.
- [ ] Keyboard → code-editor keys; mouse → pointer; controller → game buttons (report-descriptor parsing).
- [ ] If not viable without hardware mods: document findings and close in favor of the Bluetooth issue.

## References

- ESP-IDF USB Host (ESP32-S3): https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/usb_host.html
- ESP-IDF USB Host HID example (keyboard/mouse, boot protocol): https://github.com/espressif/esp-idf/blob/master/examples/peripherals/usb/host/hid/README.md
- Arduino ESP32-S3 USB Host HID keyboard (wiring + 5V notes): https://github.com/esp32beans/ESP32_USB_Host_HID
- ESP32-S3 + mini keyboard/touchpad over USB host: https://github.com/rtek1000/ESP32-S3_USB_Host_HID_Keyboard
- USB keyboard on an ESP32 touch display (LVGL + USB host walkthrough): https://www.elektroda.com/news/news4166228.html



---

## Note: this is the hard path *on the S3* — a P4-class board makes USB host easy

Everything above is about the **T-Deck Plus (ESP32-S3)**, where USB host is gated by no VBUS source on the single USB-C and the OTG/serial shared-PHY problem. On an **ESP32-P4** board those blockers largely vanish, so if we move to P4-class prototype hardware (tracked in #12), USB host becomes a much more reasonable feature:

- **ESP32-P4 has USB 2.0 OTG High-Speed (480 Mbps)** — far beyond the S3's full-speed — and ESP-IDF ships a [USB Host HID example for the P4](https://docs.espressif.com/projects/esp-idf/en/stable/esp32p4/api-reference/peripherals/usb_host.html).
- P4 dev boards (e.g. the Waveshare ESP32-P4-WIFI6-Touch-LCD-7B) expose a **dedicated USB Type-A port wired as OTG 2.0 HS** — a real host port with its own VBUS, **separate** from the USB-C programming/UART ports. So you keep serial/flash *and* a plugged-in keyboard at the same time (no shared-PHY tradeoff).
- **Multiple devices (keyboard + mouse + gamepad) work via a USB hub:** ESP-IDF's [External Hub Driver](https://docs.espressif.com/projects/esp-idf/en/stable/esp32p4/api-reference/peripherals/usb_host/usb_host_notes_ext_hub.html) supports single (`CONFIG_USB_HOST_HUBS_SUPPORTED`) and multi-level (`CONFIG_USB_HOST_HUB_MULTI_LEVEL`) hubs; the P4 has 16 channels and runs multiple HID class drivers at once.

Caveat: the P4 is a different chip (RISC-V, no built-in radio — Wi-Fi/BLE come from an ESP32-C6 companion), so adopting it is a new firmware target, not just an input feature. That board decision lives in **#12**; this issue (S3 USB host) stays parked unless we either (a) confirm a powered-OTG hack on the T-Deck or (b) move to P4.

## Comments (2)

### nikola-j — 2026-06-26

**Blocked — why:** plugging in a USB keyboard/mouse/joypad needs **USB-host** support, but the T-Deck's USB is **device-mode** (it's the serial/flash port). USB-host needs OTG-capable wiring/hardware (e.g. the ESP32-P4 in #12) *and* a MicroPython build that exposes a USB-host HID stack — neither exists today. **Unblocks when:** USB-host-capable hardware is chosen + the firmware gains host HID. (The on-screen keyboard + T-Deck keyboard cover input meanwhile.)

### nikola-j — 2026-06-29

Closing — USB-host is **not viable on the T-Deck Plus (ESP32-S3)**: the single USB-C has no VBUS source for a downstream device, and the OTG/serial controllers share one PHY (host mode would kill the serial console). Nothing to build on current hardware.

USB-host **is** viable on **ESP32-P4** — a dedicated USB-A port wired as OTG 2.0 HS with its own VBUS, ESP-IDF's USB Host HID example, and hub support for multiple devices. So this feature lives under the **P4 board evaluation (#12)**, and the meanwhile input path is **Bluetooth-HID (#26)**. Reopen only if we confirm a powered-OTG hack on the T-Deck or move to P4.
