// THE DRIVER'S KEYS on a board without PSRAM. ESP-IDF's driver makes a block
// for each network key it installs and, at a router's renewal of the group
// key, the new one's before it frees the old one's. The router picks the
// moment, so on a C3 a renewal while a session filled the heap's foot left
// 184 bytes in the middle of the largest free run until the next restart.
//
// The places are one block of the heap made with the boot's own and lent to
// the driver a key at a time: the pairwise key's, the group's two and the one
// a renewal holds beside them. A key that finds none free comes from the heap,
// as it did, and so does everything that is not of a key's size. A frame of
// that size may borrow a place for its short life. A place given back is wiped
// before it is lent again.
//
// Pure over the two functions it stands in for and its includer's s_latch;
// tests/test_wifi_keys.py.
#ifndef MOY_WIFI_KEYS_H
#define MOY_WIFI_KEYS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_platform.h"

#define MOY_WIFI_KEY 184u       // the driver's 168 bytes and a key's 16...
#define MOY_WIFI_KEY_LONG 200u  // ...or 32
#define MOY_WIFI_KEYS 4u

// One block, its own bookkeeping included: a C3's static DRAM is pinned.
static struct {
    void *(*make)(size_t n);
    void (*give)(void *p);
    uint32_t lent;              // a bit for each place
    uint32_t at[MOY_WIFI_KEYS][MOY_WIFI_KEY_LONG / sizeof(uint32_t)];
} *s_keys;

static void *wifi_key_make(size_t n) {
    void *p = NULL;
    if (n == MOY_WIFI_KEY || n == MOY_WIFI_KEY_LONG) {
        portENTER_CRITICAL(&s_latch);
        for (unsigned i = 0; i < MOY_WIFI_KEYS && p == NULL; i++) {
            if (!(s_keys->lent & (1u << i))) {
                s_keys->lent |= 1u << i;
                p = s_keys->at[i];
            }
        }
        portEXIT_CRITICAL(&s_latch);
    }
    return p != NULL ? p : s_keys->make(n);
}

static void wifi_key_give(void *p) {
    uintptr_t off = (uintptr_t)p - (uintptr_t)s_keys->at;
    if (off >= sizeof(s_keys->at)) {
        s_keys->give(p);
        return;
    }
    // Its borrower's until the bit goes, so only the bit needs the latch.
    volatile uint32_t *w = p;
    for (size_t k = 0; k < MOY_WIFI_KEY_LONG / sizeof(uint32_t); k++) {
        w[k] = 0;
    }
    portENTER_CRITICAL(&s_latch);
    s_keys->lent &= ~(1u << (off / MOY_WIFI_KEY_LONG));
    portEXIT_CRITICAL(&s_latch);
}

// The places made and `make` and `give` stood in for, once, before the
// driver's first initialising; where the boot has no room for them, neither.
static void wifi_keys_keep(void *(**make)(size_t n), void (**give)(void *p)) {
    if (s_keys != NULL || (s_keys = (*make)(sizeof(*s_keys))) == NULL) {
        return;
    }
    s_keys->make = *make;
    s_keys->give = *give;
    s_keys->lent = 0;
    *make = wifi_key_make;
    *give = wifi_key_give;
}

#endif
