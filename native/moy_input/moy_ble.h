// moy_input's BLE HID central, the board half (moy_ble_task.c): the NimBLE
// host's lifecycle and the verbs the frame asks of the machine (moy_hid.h).
// Every call answers false where the board takes no BLE (MOY_INPUT_BLE).

#ifndef MOY_BLE_H
#define MOY_BLE_H

#include <stdbool.h>
#include <stdint.h>

#include "moy_hid.h"

enum {
    MOY_BLE_ENABLE = 0,
    MOY_BLE_DISABLE,
    MOY_BLE_DISCOVER,       // the picker's scan
    MOY_BLE_PICK,           // pair the address and connect it
    MOY_BLE_FORGET,         // every paired peripheral and every bond
    MOY_BLE_SCAN,           // a background scan now
    MOY_BLE_FORGET_ONE,     // the address, its link and its bond
};

// The machine, made on first ask with its settings read from NVS; NULL where
// the board takes no BLE. Its fields are read by the frame without the host
// task's lock: a status, never a decision.
moy_hid_t *moy_ble_hid(void);
// Bring the NimBLE host up (the controller first, on a hosted board). The
// console starts it and keeps it up (Settings' switch is a verb that leaves the
// host running) but for one restart: a start that came up beside a game stops
// and starts again once the game is gone and nobody uses it (moy_hid_moves).
// stop answers whether it took a running host down.
//
// On a chip whose radio is its own the start is THE SRAM BUDGET's
// (native/moy_play/moy_play.h, BLE): with too little internal SRAM nothing is
// made, the person is told, false comes back with the machine's error saying
// it, and the start waits: moy_ble_frame makes it once there is room, unless
// it is turned off first. A Lua run that begins meanwhile leaves its room
// (device/moycore_glue.py, `_ble_room`).
bool moy_ble_start(void);
// Where the radio is another chip's: the host's task, made at the boot and
// parked (moy_ble_task.c, THE HOST TASK).
void moy_ble_reserve(void);
// Once a console frame, on the VM's task: the machine's frame (moy_hid_frame),
// a start that waits tried again each second, and the restart above.
void moy_ble_frame(moy_hid_t *h);
bool moy_ble_stop(void);
bool moy_ble_up(void);
void moy_ble_page(bool on);             // Settings' pairing page opened or closed
// Queue a verb for the host task.
bool moy_ble_verb(uint8_t verb, const moy_hid_addr_t *addr);

// The `ble` API's GAP master procedures (moy_gatt_task.c), run on the host
// task over the master the keyboard machine shares (moy_scan.h); each outcome
// comes back through moy_gatt_on_*. A scan of 0 ms ends the app's scan.
void moy_ble_app_scan(uint32_t ms);
void moy_ble_app_connect(const uint8_t addr[6], uint8_t type);
void moy_ble_app_cancel(uint16_t conn);

#endif // MOY_BLE_H
