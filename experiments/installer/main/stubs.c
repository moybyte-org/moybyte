// What native/moy_net/moy_ota.c's pure half takes from the kernel, for an
// image with no kernel: its allocator and its hash, as moy_net_port.c has them
// on a board. The network half is never called.
#include <stdint.h>
#include <stdlib.h>

#include "mbedtls/sha256.h"

void *moy_net_alloc(size_t n) {
    return calloc(1, n);
}

void moy_net_free(void *p) {
    free(p);
}

void moy_net_sha256(const void *p, size_t n, uint8_t out[32]) {
    mbedtls_sha256(p, n, out, 0);
}
