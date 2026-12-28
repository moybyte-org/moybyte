// moy_pad3: the Faces Gamepad3's keys; moy_drivers.h has the contract, moy_face.c
// the probe.

#include "moy_drivers.h"

#include "moy_input.h"

// The byte's bits in order, each the table's button.
static const char *const PAD3_BUTTONS[8] = {
    "up", "down", "left", "right", "a", "b", "select", "start",
};

static uint32_t bit_of(const char *name) {
    for (unsigned i = 0; i < MOY_INPUT_BUTTONS; i++) {
        const char *a = MOY_INPUT_NAMES[i], *b = name;
        while (*a && *a == *b) {
            a++;
            b++;
        }
        if (*a == 0 && *b == 0) {
            return 1u << i;
        }
    }
    return 0;
}

uint32_t moy_pad3_buttons(uint8_t raw) {
    uint32_t held = 0;
    for (int i = 0; i < 8; i++) {
        if (!(raw & (1u << i))) {
            held |= bit_of(PAD3_BUTTONS[i]);
        }
    }
    return held;
}

#define PAD3_LEFT 0x04u
#define PAD3_RIGHT 0x08u
#define PAD3_A 0x10u
#define PAD3_B 0x20u
#define PAD3_SELECT 0x40u

uint32_t moy_pad3_held(uint8_t raw, bool game, uint8_t *chorded) {
    uint8_t down = (uint8_t)~raw;
    *chorded &= down;
    uint32_t chord = 0;
    if (down & PAD3_SELECT) {
        *chorded |= down & (uint8_t)(PAD3_A | PAD3_B | (game ? 0 : PAD3_LEFT | PAD3_RIGHT));
        if (down & PAD3_A) {
            chord |= bit_of("x");
        }
        if (down & PAD3_B) {
            chord |= bit_of("y");
        }
        if (!game && (down & PAD3_LEFT)) {
            chord |= bit_of("l");
        }
        if (!game && (down & PAD3_RIGHT)) {
            chord |= bit_of("r");
        }
    }
    return moy_pad3_buttons((uint8_t)~(down & ~*chorded)) | chord;
}

void moy_pad3_pass(moy_face_t *f, const moy_i2c_t *bus) {
    if (f->gate && !f->int_low) {
        return;                         // nothing new: the face would answer stale bytes
    }
    f->last_read_ms = bus->ms(bus->ctx);
    uint8_t reg = MOY_PAD3_KEY_REG, raw;
    f->reads++;
    if (bus->write_read(bus->ctx, f->addr, &reg, 1, &raw, 1) != 0) {
        f->errors++;
        return;
    }
    if (raw == 0x00) {
        return;                         // the firmware's stale buffer, not eight buttons
    }
    if (raw != f->raw) {
        f->raw = raw;
        moy_input_set_mask(f->table, f->src,
                           moy_pad3_held(raw, moy_input_cart_keys(f->table), &f->chorded));
    }
}
