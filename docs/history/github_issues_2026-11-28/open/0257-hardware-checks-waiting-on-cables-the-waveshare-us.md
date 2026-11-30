# #257 — Hardware checks waiting on cables: the Waveshare USB drive, the Guition P4's high-speed port and its C6

- **State:** OPEN
- **Labels:** area:hardware, maturity:device
- **Author:** nikola-j
- **Created:** 2026-11-11
- **Updated:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/257

## Description

**Logged 2026-11-11 (owner):** three on-glass checks that need hardware the owner doesn't have to hand. Moved from #246, so the OS tracker can close with the 2026-11 release.

- [ ] **The Waveshare P4's USB drive** (USB mass storage, 31bdea54e, 2ac0cbc09, 2822b83eb; `docs/os_2026-11/between_apps.md`). The board shows its SD card to a computer on the high-speed OTG port, the USB-A socket that also hosts the `usb` device API.
  - The check needs a USB-A-to-A cable, or A-to-C. The owner has neither yet.
  - Steps:
    1. Put an SD card in the board.
    2. Turn on Settings → General → USB drive.
    3. Check the computer mounts the card, and copy a file.
    4. Eject, then turn the setting off.
    5. Check the console takes the card back.
  - The same port's host was confirmed on 2026-11-11 with a Logitech receiver (VID 0x046D, PID 0xC53F). That test found the host claims only a device's first interface (#83).
- [ ] **The Guition P4's high-speed connector.** Find which connector, if any, reaches the P4's high-speed OTG port on this unit (`firmware/guition_jc8012p4a1c/README.md`, USB row). Then repeat the host check (a USB keyboard or receiver through `moy_usb`) and the USB drive check there.
- [ ] **The C6 cable flash on the Guition P4.** Flash the Waveshare's `c6_slave/` image onto the Guition P4's ESP32-C6 over its UART header, so ESP-NOW works there; Guition's ESP-Hosted 2.3.2 slave refuses every OTA. Procedure: the board README's C6 section. Search online for known traps before flashing vendor firmware.
