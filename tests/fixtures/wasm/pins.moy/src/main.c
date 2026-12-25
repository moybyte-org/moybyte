// Pins C: moy_pin_write and moy_pin_read (sdk/include/moybyte/cart.h) in one
// source, built to main.wasm and to a native module. Each answer is a pmem
// cell: tests/test_verb_fronts.py reads them.

#include <stdint.h>

#include "moybyte/cart.h"

void init(void) {
    moy_pmem(1, moy_pin_write(28, 1), 1);
    moy_pmem(2, moy_pin_read(28), 1);
    moy_pmem(3, moy_pin_write(28, 0), 1);
    moy_pmem(4, moy_pin_read(28), 1);
    moy_pmem(5, moy_pin_write(99, 1), 1);
    moy_pmem(6, moy_pin_read(99), 1);
    moy_pmem(0, 1, 1);
}

void update(float dt) {
    (void)dt;
}

void draw(void) {
    moy_cls(1);
}
