// The packet references' slots (moy_rxref.c): which of MOY_RXREF_N are free,
// a bit each, portable so the host's tests hold it. The caller locks.

#ifndef MOY_RXREF_H
#define MOY_RXREF_H

#include <stddef.h>
#include <stdint.h>

#define MOY_RXREF_N 64                  // the WiFi driver's dynamic receive buffers
#define MOY_RXREF_WORDS (MOY_RXREF_N / 32)

static inline void moy_rxref_init(uint32_t *freed) {
    for (int w = 0; w < MOY_RXREF_WORDS; w++) {
        freed[w] = UINT32_MAX;
    }
}

// A free slot, taken; -1 when there is none.
static inline int moy_rxref_take(uint32_t *freed) {
    for (int w = 0; w < MOY_RXREF_WORDS; w++) {
        if (freed[w] != 0u) {
            int b = __builtin_ctz(freed[w]);
            freed[w] &= freed[w] - 1u;
            return w * 32 + b;
        }
    }
    return -1;
}

static inline void moy_rxref_give(uint32_t *freed, int slot) {
    freed[slot / 32] |= (uint32_t)1u << (slot % 32);
}

// The pool, made once at the boot (moy_wifi_reserve).
void moy_rxref_reserve(void);

#endif
