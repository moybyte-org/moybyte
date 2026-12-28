// moy_face: which face stands on the Faces bus, and its pass; moy_drivers.h has
// the contract, moy_pad3.c and moy_kb3.c the faces.

#include <string.h>

#include "moy_drivers.h"

void moy_face_init(moy_face_t *f, moy_input_t *table, uint32_t pad, uint32_t kbd) {
    memset(f, 0, sizeof(*f));
    f->addr = MOY_FACE_ADDR;
    f->raw = 0xFF;
    f->table = table;
    f->src = pad;
    f->kb.kbd.table = table;
    f->kb.kbd.src = kbd;
}

void moy_face_probe(moy_face_t *f, const moy_i2c_t *bus) {
    uint8_t reg = MOY_FACE_MODEL_REG, model = 0;
    f->model = 0;
    if (bus->write_read(bus->ctx, f->addr, &reg, 1, &model, 1) == 0
        && (model == MOY_PAD3_MODEL || model == MOY_KB3_MODEL)) {
        f->model = model;
    }
    f->last_read_ms = bus->ms(bus->ctx);
    if (f->model == MOY_KB3_MODEL) {
        moy_kb3_start(f, bus);
    }
}

void moy_face_pass(moy_face_t *f, const moy_i2c_t *bus) {
    if (f->model == MOY_PAD3_MODEL) {
        moy_pad3_pass(f, bus);
    } else if (f->model == MOY_KB3_MODEL) {
        moy_kb3_pass(f, bus);
    } else if (++f->reprobe >= MOY_TOUCH_REPROBE) {     // a face plugged in later
        f->reprobe = 0;
        moy_face_probe(f, bus);
    }
}

size_t moy_face_sizeof(void) {
    return sizeof(moy_face_t);
}
