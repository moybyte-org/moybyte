# #98 — [tracker] Input — keyboard / trackball / touch across form factors

- **State:** OPEN
- **Labels:** tracker, area:input, maturity:device
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/98

## Description

**Living tracker** for the input model across form factors: physical keys, trackball, touch, and external devices.

**Maturity:** ⑤ device. The T-Deck keyboard, trackball and touch work, and input runs on a dedicated poller thread. A BLE keyboard pairs on every console board (`device/ble_keyboard.py`, #26).

**Known gaps / wishlist** (add freely):
- [x] On-screen touch controls + web/phone keyboard + unified input model (#42, closed). The pad and soft keyboard live on the browser page, and a cart declares an `input` hint.
- [ ] External BLE keyboard / mouse / joypad (#26). The keyboard is done on every console board and the boot mouse landed (6ad897709); the gamepad is not built.
- [ ] P4 USB-HID host (#83)
- [x] ~~T-Deck USB-CDC RX is dead on the shipped loop~~: FIXED by the mainline port (#201, 2026-08-16: USB-Serial/JTAG primary console). The fork and its CDC are deleted, and the T-Deck runs the shared dev channel under the desktop (`tests/test_tdeck_on_glass.py` attaches to it).

**Member issues:** #26 · #42 (nested below).
