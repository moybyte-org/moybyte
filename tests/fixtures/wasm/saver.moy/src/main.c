// Saver C: a compiled cart whose native module writes its file from a
// thread of its own (native/moy_elf/moy_os.c, THE WRITE OFF THE FRAME), for
// tests/test_native_write.py. "saves/a.sav" is 64 KB of one byte, the count
// of its writes. A press of A counts one and writes it, LEFT writes count
// after count until the cart ends, UP stores through address 0 (a fault where
// the module runs isolated, a P4), and B quits. Its frame is colour 1 with
// its first pixel 4 before any write, 5 with one on its way, 6 with the last
// one kept and 7 with it refused, and its second the frame's number, 0 to
// 15. Its wasm module, one thread, writes where it is pressed.

#include <stdint.h>
#include <string.h>

#include "moybyte/cart.h"

#define SAVE "saves/a.sav"
#define N 65536

static uint8_t buf[N];
static volatile uint8_t count;
static volatile int32_t state, on;
static int32_t frames;

static void write_once(void) {
    memset(buf, ++count, N);
    state = moy_write(SAVE, sizeof SAVE - 1, buf, N) == 0 ? 2 : 3;
}

#ifndef __wasm__
#include <pthread.h>

static void *writer(void *arg) {
    (void)arg;
    do {
        write_once();
    } while (on);
    return NULL;
}

static void write_it(void) {
    pthread_t t;
    state = 1;
    if (pthread_create(&t, NULL, writer, NULL) != 0) {
        state = 3;
        return;
    }
    pthread_detach(t);
}
#else
static void write_it(void) {
    write_once();
}
#endif

void init(void) {
    uint8_t kept;
    if (moy_read(SAVE, sizeof SAVE - 1, 0, &kept, 1) >= 1) {
        count = kept;
    }
}

void update(float dt) {
    (void)dt;
    if (moy_btnp(MOY_UP, 0)) {
        *(volatile int32_t *)0 = 1;
    }
    if (moy_btnp(MOY_B, 0)) {
        moy_quit();
    }
    if (state != 1 && !on && (moy_btnp(MOY_A, 0) || moy_btnp(MOY_LEFT, 0))) {
        on = moy_btnp(MOY_LEFT, 0);
        write_it();
    }
    frames++;
}

void draw(void) {
    moy_cls(1);
    moy_pix(0, 0, 4 + state);
    moy_pix(1, 0, frames & 15);
}
