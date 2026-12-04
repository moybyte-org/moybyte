# Gamepad report maps

Report descriptors of real pads, the input of `tests/test_gamepad_input.py`:
each is parsed by `native/moy_input/moy_hidrep.c` and its reports decoded
through it. A `.bin` is the descriptor's bytes as the device sends them
(USB GET_DESCRIPTOR, or BLE's Report Map characteristic).

| file | pad | how it was got |
|---|---|---|
| `8bitdo_micro_dinput_usb.bin` | 8BitDo Micro (2dc8:9020) in its D-input (Android) mode, by cable | read off the Guition P4's USB host (`moy_usb.hid_map`), 2026-12-04 |
| `dualshock4_usb.bin` | Sony DualShock 4 (CUH-ZCT2E), by cable | DJm00n/ControllersInfo, `dualshock4/dualshock4_hid_report_descriptor.bin` (a Wireshark capture) |
| `dualsense_usb.bin` | Sony DualSense (CFI-ZCT1W), by cable | DJm00n/ControllersInfo, `dualsense/dualsense_hid_report_descriptor.bin` |
| `xbox_series_ble.bin` | Xbox Wireless Controller (model 1914, firmware 5.x), over BLE | DJm00n/ControllersInfo, `xboxone/xboxone_model_1914_bluetoothle_hid_report_descriptor.bin`, the same bytes as its model 1708 dumps at firmware 5.13 and 5.17 |
| `stadia_ble.bin` | Google Stadia Controller (H2B), over BLE | DJm00n/ControllersInfo, `stadiacontroller/stadiacontroller_bluetoothle_hid_report_descriptor.bin` |
| `luna_ble.bin` | Amazon Luna Controller (T28B69), over BLE | DJm00n/ControllersInfo, `lunacontroller/luna_bluetoothle_hid_report_descriptor.bin` |
| `switch_pro_usb.bin` | Nintendo Switch Pro Controller (HAC-013), by cable | DJm00n/ControllersInfo, `switchpro/switchpro_hid_report_descriptor.bin` |

ControllersInfo is https://github.com/DJm00n/ControllersInfo; each of its
`.txt` files beside a `.bin` is that descriptor decoded item by item. Which
HID button sits where on a pad is not in its map: the layouts in
`native/moy_input/moy_hid.h` (THE PAD) say where each comes from.
