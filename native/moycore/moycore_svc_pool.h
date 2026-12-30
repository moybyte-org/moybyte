// moycore_svc_pool: the services' pool in pieces (moycore_svc.h, THE POOL), included by
// moycore_svc.c alone and by its host test over a heap of its own
// (tests/test_svc_pool.py).
//
// The first piece is the boot's and stays. A block no piece has room for makes another
// one, and svc_pool_trim, after a service's state has closed, gives back every made one
// that holds nothing. One lock is over the pieces and their heaps; a piece is made and
// given back outside it.
#ifndef MOYCORE_SVC_POOL_H
#define MOYCORE_SVC_POOL_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "multi_heap.h"
#include "../moy_kernel/moy_kmem.h"
#include "../moy_kernel/moy_sync.h"
#include "moycore_svc.h"

typedef struct {
    uint8_t *at;                // NULL: no piece here
    multi_heap_handle_t heap;
    uint32_t blocks;            // alive in it
} svc_piece_t;

static svc_piece_t s_piece[MOYCORE_SVC_POOL_PIECES];
static MOY_SYNC_LOCK_T s_pool_lock = MOY_SYNC_LOCK_INIT;
static uint32_t s_pool_misses;
static size_t s_pool_used, s_pool_high;

// One more piece, in the first free place from `i` on.
static bool svc_pool_grow(int i) {
    uint8_t *at = moy_kalloc(MOYCORE_SVC_POOL_BYTES, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
    multi_heap_handle_t heap = at != NULL ? multi_heap_register(at, MOYCORE_SVC_POOL_BYTES) : NULL;
    bool put = false;
    if (heap != NULL) {
        MOY_SYNC_LOCK(&s_pool_lock);
        for (; i < (int)MOYCORE_SVC_POOL_PIECES && !put; i++) {
            if (s_piece[i].at == NULL) {
                s_piece[i] = (svc_piece_t) { at, heap, 0u };
                put = true;
            }
        }
        MOY_SYNC_UNLOCK(&s_pool_lock);
    }
    if (!put) {
        moy_kfree(at);
    }
    return put;
}

// The piece `p` lies in, or NULL. A block's piece stands while the block lives, so its
// owner may ask with no lock.
static svc_piece_t *svc_pool_of(const void *p) {
    for (int i = 0; p != NULL && i < (int)MOYCORE_SVC_POOL_PIECES; i++) {
        const uint8_t *at = s_piece[i].at;
        if (at != NULL && (const uint8_t *)p >= at
            && (const uint8_t *)p < at + MOYCORE_SVC_POOL_BYTES) {
            return &s_piece[i];
        }
    }
    return NULL;
}

// Under the lock: `n` bytes counted in, `was` out.
static void svc_pool_count(size_t was, size_t n) {
    s_pool_used += n - was;
    if (s_pool_used > s_pool_high) {
        s_pool_high = s_pool_used;
    }
}

static void *svc_pool_take(size_t n) {
    void *q = NULL;
    MOY_SYNC_LOCK(&s_pool_lock);
    for (int i = 0; i < (int)MOYCORE_SVC_POOL_PIECES && q == NULL; i++) {
        if (s_piece[i].at != NULL && (q = multi_heap_malloc(s_piece[i].heap, n)) != NULL) {
            s_piece[i].blocks++;
            svc_pool_count(0u, multi_heap_get_allocated_size(s_piece[i].heap, q));
        }
    }
    MOY_SYNC_UNLOCK(&s_pool_lock);
    return q;
}

// `n` bytes from the pool, a piece made for them where none has room; NULL where there
// is no boot's piece, or no more can be made.
static void *svc_pool_alloc(size_t n) {
    if (s_piece[0].at == NULL) {
        return NULL;
    }
    void *q = svc_pool_take(n);
    if (q == NULL && svc_pool_grow(1)) {
        q = svc_pool_take(n);
    }
    if (q == NULL) {
        s_pool_misses++;
    }
    return q;
}

static void svc_pool_free(svc_piece_t *c, void *p) {
    MOY_SYNC_LOCK(&s_pool_lock);
    svc_pool_count(multi_heap_get_allocated_size(c->heap, p), 0u);
    multi_heap_free(c->heap, p);
    c->blocks--;
    MOY_SYNC_UNLOCK(&s_pool_lock);
}

// `p`, a block of piece `c`, at `n` bytes in the same piece; NULL, and `p` as it was,
// where that has no room.
static void *svc_pool_resize(svc_piece_t *c, void *p, size_t n) {
    MOY_SYNC_LOCK(&s_pool_lock);
    size_t was = multi_heap_get_allocated_size(c->heap, p);
    void *q = multi_heap_realloc(c->heap, p, n);
    if (q != NULL) {
        svc_pool_count(was, multi_heap_get_allocated_size(c->heap, q));
    }
    MOY_SYNC_UNLOCK(&s_pool_lock);
    return q;
}

static void svc_pool_trim(void) {
    for (int i = 1; i < (int)MOYCORE_SVC_POOL_PIECES; i++) {
        uint8_t *at = NULL;
        MOY_SYNC_LOCK(&s_pool_lock);
        if (s_piece[i].at != NULL && s_piece[i].blocks == 0u) {
            at = s_piece[i].at;
            s_piece[i] = (svc_piece_t) { NULL, NULL, 0u };
        }
        MOY_SYNC_UNLOCK(&s_pool_lock);
        moy_kfree(at);
    }
}

#endif // MOYCORE_SVC_POOL_H
