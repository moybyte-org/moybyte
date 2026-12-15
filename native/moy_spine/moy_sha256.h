// moy_sha256: SHA-256 (FIPS 180-4), streamed: init, update as the bytes come,
// final for the 32-byte digest.
#pragma once

#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint32_t h[8];
    uint64_t len;
    uint8_t buf[64];
    uint32_t fill;
} moy_sha256_t;

void moy_sha256_init(moy_sha256_t *s);
void moy_sha256_update(moy_sha256_t *s, const void *p, size_t n);
void moy_sha256_final(moy_sha256_t *s, uint8_t out[32]);
