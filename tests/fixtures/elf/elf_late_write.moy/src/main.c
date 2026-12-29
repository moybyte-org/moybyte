// Late Write: a game that writes a quarter of a megabyte as it is stopped
// (native/moy_elf/moy_os.c, THE WRITE OFF THE FRAME). `saves/late` is the run's
// number, one past the file's before, and bytes that follow from it.
#include <stdint.h>
#include <stdlib.h>

#include "moybyte/cart.h"

#define SIZE 262144

#if !defined(__wasm__)
static uint8_t *g_late;

static void ending(void) {
    moy_write("saves/late", 10, g_late, SIZE);
}
#endif

void init(void) {
#if !defined(__wasm__)
    uint8_t run = 0;
    moy_read("saves/late", 10, 0, &run, 1);
    g_late = malloc(SIZE);
    if (g_late == NULL) {
        return;
    }
    run++;
    for (int i = 0; i < SIZE; i++) {
        g_late[i] = (uint8_t)(run + i * 7);
    }
    atexit(ending);
    moy_pmem(0, run, 1);
#endif
}

void update(float dt) {
    (void)dt;
}

void draw(void) {
    moy_cls(3);
}
