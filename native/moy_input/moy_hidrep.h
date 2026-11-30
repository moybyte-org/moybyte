// moy_hidrep: HID reports, whatever carries them -- a report descriptor
// (the report map) parsed into the fields the console reads, and a report
// decoded through it into keys, a pointer's motion and buttons, and consumer
// (media) usages. Pure: no transport, no lock, no table. The USB host's
// class driver (native/p4/moy_usb) parses each HID interface's report map
// with it; a device in its boot protocol is decoded through the boot
// layouts, which are the HID specification's boot descriptors (appendix B)
// parsed by the same parser. What a decoded report does to the console is
// moy_hidin.h's.
//
// WHAT IS READ. Input items only, in every report ID:
//   keyboard page (7)  a variable bit field is modifiers (E0..E7) and keys
//                      (a bitmap keyboard's NKRO keys); an array is held keys
//   button page (9)    the pointer's buttons 1..8 (bit i: button i+1)
//   generic desktop    relative X, Y and Wheel (0x30, 0x31, 0x38)
//   consumer page (C)  AC Pan (0x238, relative) across; an array's or a
//                      variable bit's usage is a media key held
// Constant fields are padding; absolute pointers (tablets, touch), system
// control, LEDs and outputs are not read. A keyboard array holding
// ErrorRollOver (usage 1) decodes as no key report, so the keys held stay.
//
// GAMEPADS are not read yet (#10's gamepad row).

#ifndef MOY_HIDREP_H
#define MOY_HIDREP_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MOY_HIDREP_FIELDS 40        // fields a map keeps; more are dropped
#define MOY_HIDREP_KEYS 10          // keys one report holds down at once

enum {
    MOY_HIDREP_KEYBITS = 1,         // variable bits on the keyboard page
    MOY_HIDREP_KEYARRAY,            // keyboard usages, an array
    MOY_HIDREP_BUTTONS,             // variable bits on the button page
    MOY_HIDREP_X,
    MOY_HIDREP_Y,
    MOY_HIDREP_WHEEL,
    MOY_HIDREP_PAN,
    MOY_HIDREP_CONSUMER,            // consumer usages, an array
    MOY_HIDREP_CONSUMER_BIT,        // one consumer usage, a variable bit
};

// What a map's reports carry, and what one decoded report held.
enum {
    MOY_HIDREP_HAS_KEYS = 1,
    MOY_HIDREP_HAS_MOUSE = 2,
    MOY_HIDREP_HAS_CONSUMER = 4,
};

typedef struct {
    uint8_t id;                     // the report ID (0: the map has none)
    uint8_t role;                   // MOY_HIDREP_KEYBITS ...
    uint8_t size, count;            // bits per value, values
    uint16_t bit;                   // the first value's bit, after the ID byte
    uint16_t usage;                 // the first value's usage (a range's minimum)
    int32_t lmin, lmax;             // the logical range (an array's index base)
    bool sign;                      // values are two's complement
} moy_hidrep_field_t;

typedef struct {
    moy_hidrep_field_t f[MOY_HIDREP_FIELDS];
    uint8_t n;
    bool ids;                       // every report starts with its ID
    uint8_t has;                    // MOY_HIDREP_HAS_*, over every report
} moy_hidrep_map_t;

typedef struct {
    uint8_t has;                    // MOY_HIDREP_HAS_*: what this report carried
    uint8_t mods;                   // the keyboard's modifiers (bit i: usage E0+i)
    uint8_t keys[MOY_HIDREP_KEYS];  // usages held, no modifier, none repeated
    uint8_t nkeys;
    uint8_t buttons;                // bit i: button i+1
    int16_t dx, dy;                 // motion, right and down
    int16_t wheel, pan;             // notches: away from the user, right
    uint16_t usage;                 // the consumer usage held, 0 none
} moy_hidrep_in_t;

// A report descriptor -> its map: the fields' count, or -1 for a malformed
// descriptor (a long item, an item past the end, a Pop with nothing pushed).
int moy_hidrep_parse(const uint8_t *desc, size_t n, moy_hidrep_map_t *map);

// The boot protocol's layouts: MOY_HIDREP_HAS_KEYS (the eight-byte keyboard
// report) or MOY_HIDREP_HAS_MOUSE (buttons, X, Y, and the wheel byte most
// mice send after them).
void moy_hidrep_boot(moy_hidrep_map_t *map, uint8_t kind);

// One report through its map: false for a report the map has no field of
// (an unknown ID, a report too short for any field).
bool moy_hidrep_decode(const moy_hidrep_map_t *map, const uint8_t *r, size_t n,
                       moy_hidrep_in_t *out);

#endif // MOY_HIDREP_H
