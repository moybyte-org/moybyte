// What native/moy_net/moy_ota.c's judging half needs of its net layer, on the
// host: the installer links the same four on a board
// (native/moy_installer/app/main/installer_main.c), over the chip's SHA.
#include <stdlib.h>

#include "moy_net.h"
#include "moy_ota.h"

void *moy_net_alloc(size_t n) {
    return calloc(1, n);
}

void *moy_net_alloc_lasting(size_t n) {
    return calloc(1, n);
}

void moy_net_free(void *p) {
    free(p);
}

void moy_net_sha256(const void *p, size_t n, uint8_t out[32]) {
    moy_sha256_t s;
    moy_sha256_init(&s);
    moy_sha256_update(&s, p, n);
    moy_sha256_final(&s, out);
}
