// The PSRAM ledger off a board (moy_mem.h): its heap is the C library's, and
// a test stands in a board's PSRAM with a fake heap of that many bytes
// (moy_mem_host_fake), as moy_share_use stands in a board's line. Never in
// an image.

#ifndef MOY_ON_BOARD

#define _POSIX_C_SOURCE 200112L       // posix_memalign

#include <stdlib.h>
#include <string.h>

#include "moy_kmem.h"
#include "moy_mem.h"

void moy_mem_host_remake(const moy_mem_ops_t *ops, uint32_t entries);
bool moy_mem_host_locked(void);

#define HOST_ENTRIES 4096u

static void *libc_alloc(size_t n, size_t align, unsigned flags) {
    void *p = NULL;
    if (align > sizeof(void *)) {
        if (posix_memalign(&p, align, n) != 0) {
            return NULL;
        }
    } else {
        p = malloc(n);
    }
    if (p != NULL && (flags & MOY_KMEM_ZERO)) {
        memset(p, 0, n);
    }
    return p;
}

static void libc_free(void *p) {
    free(p);
}

static bool never_internal(const void *p) {
    (void)p;
    return false;
}

static const moy_mem_ops_t LIBC = { libc_alloc, libc_free, NULL, NULL, never_internal };

const moy_mem_ops_t *moy_mem_platform(uint32_t *entries) {
    *entries = HOST_ENTRIES;
    return &LIBC;
}

// THE FAKE HEAP: `size` bytes, whose largest free block is what the test
// set (moy_mem_host_fake_largest) or else all that is free. A call into it
// under the ledger's lock is counted (moy_mem_host_fake_read).
typedef union {
    size_t n;
    long double align;          // what follows the header is aligned as malloc's
} fake_hdr_t;

static struct {
    size_t size, used, largest;
    uint32_t allocs, frees, locked;
} F;

static size_t fake_free(void) {
    return F.size - F.used;
}

static size_t fake_largest(void) {
    size_t f = fake_free();
    return F.largest != 0u && F.largest < f ? F.largest : f;
}

static void *fake_alloc(size_t n, size_t align, unsigned flags) {
    (void)align;
    F.locked += moy_mem_host_locked() ? 1u : 0u;
    if (n > fake_largest()) {
        return NULL;
    }
    fake_hdr_t *h = libc_alloc(sizeof(fake_hdr_t) + n, 0u, flags);
    if (h == NULL) {
        return NULL;
    }
    h->n = n;
    F.used += n;
    F.allocs++;
    return h + 1;
}

static void fake_release(void *p) {
    F.locked += moy_mem_host_locked() ? 1u : 0u;
    fake_hdr_t *h = (fake_hdr_t *)p - 1;
    F.used -= h->n;
    F.frees++;
    free(h);
}

static const moy_mem_ops_t FAKE = { fake_alloc, fake_release, fake_free, fake_largest,
                                    never_internal };

// The ledger made again over a fake heap of `size` bytes and a table of
// `entries`; 0 bytes: over the C library again, as the host runs.
void moy_mem_host_fake(uint32_t size, uint32_t entries) {
    moy_mem_host_remake(NULL, 0u);      // the old fake's blocks go back to it first
    memset(&F, 0, sizeof F);
    F.size = size;
    if (size != 0u) {
        moy_mem_host_remake(&FAKE, entries);
    }
}

void moy_mem_host_fake_largest(uint32_t largest) {
    F.largest = largest;
}

// [used, allocs, frees, calls under the lock]
void moy_mem_host_fake_read(uint32_t out[4]) {
    out[0] = (uint32_t)F.used;
    out[1] = F.allocs;
    out[2] = F.frees;
    out[3] = F.locked;
}

#endif
