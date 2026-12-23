// Menu C: a compiled game with rows of its own on the pause card
// (moybyte.menuitem, sdk/include/moybyte/cart.h's moy_menu), built to
// main.wasm and to a native module. Its screen is one colour: 1, then the
// colour of the row last chosen (row 1: 8, row 2: 11). Row 2 takes itself
// away once heard. pmem 0 counts the rows heard, and is its only write: a
// run that hears none only reads its pmem. tests/test_menuitem.py drives it.

#include <stdint.h>

#include "moybyte/cart.h"

static int32_t colour = 1, heard;

void init(void) {
    moybyte_menuitem(1, "Choose another game", 19);
    moybyte_menuitem(2, "Swap sides", 10);
    moybyte_menuitem(6, "Too many", 8);
}

void moy_menu(int32_t index) {
    colour = index == 1 ? 8 : 11;
    moy_pmem(0, ++heard, 1);
    if (index == 2) {
        moybyte_menuitem(2, "", 0);
    }
}

void update(float dt) {
    (void)dt;
}

void draw(void) {
    moy_cls(colour);
}
