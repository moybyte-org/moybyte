// The glass on the host: its allocators over the C library, and the calls the
// headers keep inline, for the ctypes binding (runtime/host/glass_binding.py) and the
// fuzz driver. Pixels are zeroed and 64-byte aligned, as a board's are
// (modmoy_glass.c): a DMA engine takes no other, so a host engine's model
// (tests/fold_host.py's snapshot copy) refuses what a board's would.

#define _POSIX_C_SOURCE 200112L       // posix_memalign

#include <stdlib.h>
#include <string.h>

#include "moy_buf.h"
#include "moy_canvas.h"
#include "moy_kmem.h"
#include "moy_mem.h"

static size_t host_live_bytes;

static void *tab_alloc(size_t n) {
    return calloc(1, n ? n : 1u);
}

static void tab_release(void *p, size_t n) {
    (void)n;
    free(p);
}

// Every buffer is booked in the PSRAM ledger as a board's is (modmoy_glass.c).
static uint32_t row_of(uint8_t use) {
    return moy_mem_kind_row(use == MOY_USE_CART ? MOY_MEM_PROCS
                            : use == MOY_USE_KERNEL ? MOY_MEM_GLASS : MOY_MEM_CACHE);
}

static void *px_alloc(size_t n, uint8_t use) {
    void *p = moy_mem_take(row_of(use), n ? n : 1u, 64u, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (p != NULL) {
        host_live_bytes += n;
    }
    return p;
}

static void px_release(void *p, size_t n) {
    host_live_bytes -= n;
    (void)moy_mem_give(p);
}

// A cache made required again is uncached; any other buffer moves rows.
static void px_reuse(void *p, uint8_t use) {
    if (moy_mem_uncache(p, row_of(use)) != MOY_MEM_OK) {
        (void)moy_mem_move(p, row_of(use));
    }
}

static void px_dropped(void *ctx) {
    moy_buf_row_t *r;
    if (moy_buf_get((uint32_t)(uintptr_t)ctx, &r) == MOY_GLASS_OK) {
        host_live_bytes -= r->nbytes;
    }
    moy_glass_dropped(ctx);
}

static void *px_cache(size_t n, uint8_t order, void *ctx) {
    void *p = moy_mem_cache(order, n ? n : 1u, MOY_KMEM_PSRAM | MOY_KMEM_ZERO, px_dropped, ctx);
    if (p != NULL) {
        host_live_bytes += n;
    }
    return p;
}

static int px_keep(void *p, uint8_t order, void *ctx) {
    return moy_mem_cache_of(p, order, px_dropped, ctx) == MOY_MEM_OK ? MOY_GLASS_OK
                                                                     : MOY_GLASS_FULL;
}

static size_t px_free_total(void) {
    return 0u;
}

static size_t px_largest(void) {
    return 0u;
}

static const moy_htab_mem_t host_mem = { tab_alloc, tab_release };
static const moy_glass_px_t host_px = { px_alloc, px_release, px_reuse, px_cache, px_keep,
                                        px_free_total, px_largest };

int moy_glass_host_init(uint32_t pool_bound) {
    return moy_glass_init(&host_mem, &host_px, pool_bound);
}

size_t moy_glass_host_live_bytes(void) {
    return host_live_bytes;
}

void *moy_glass_host_px(uint32_t h) {
    moy_buf_row_t *r;
    return moy_buf_get(h, &r) == MOY_GLASS_OK ? r->px : NULL;
}

int moy_glass_host_row(uint32_t h, uint32_t out[6]) {
    moy_buf_row_t *r;
    if (moy_buf_get(h, &r) != MOY_GLASS_OK) {
        return MOY_GLASS_STALE;
    }
    out[0] = r->nbytes;
    out[1] = r->role;
    out[2] = r->origin;
    out[3] = r->owner;
    out[4] = r->holder;
    moy_owner_row_t *o;
    out[5] = r->owner != 0u && moy_owner_get(r->owner, &o) == MOY_GLASS_OK ? o->cls
        : MOY_CLASS_KERNEL;
    return MOY_GLASS_OK;
}

void *moy_glass_host_canvas_row(uint32_t h) {
    moy_canvas_row_t *r;
    return moy_canvas_get(h, &r) == MOY_GLASS_OK ? (void *)r : NULL;
}

size_t moy_glass_host_canvas_state_offset(void) {
    return offsetof(moy_canvas_row_t, st);
}

size_t moy_glass_host_canvas_pal_offset(void) {
    return offsetof(moy_canvas_row_t, pal);
}

// -- the present engines over a fake transport (tests/test_banded_panel.py) -----
//
// Every transport call is appended to a log the test reads back, so a test
// asserts the ORDER the engine drives the panel in, as the board's would see it.

#include <stdio.h>

#include "moy_present.h"

static char host_log[4096];
static size_t host_log_n;
static int host_kick_err;

static void host_note(const char *fmt, int n) {
    if (host_log_n < sizeof(host_log) - 16u) {
        host_log_n += (size_t)snprintf(host_log + host_log_n,
                                       sizeof(host_log) - host_log_n, fmt, n);
    }
}

static bool fake_wait(void *ctx) {
    (void)ctx;
    host_note("drain ", 0);
    return true;
}

static int fake_kick(void *ctx, int n) {
    (void)ctx;
    host_note("kick%d ", n);
    return host_kick_err;
}

static int fake_ship(void *ctx, int n) {
    (void)ctx;
    host_note("show%d ", n);
    return 0;
}

static const moy_banded_ops_t fake_ops = { fake_wait, fake_kick, fake_ship, NULL };
static const moy_banded_ops_t fake_ops_nokick = { fake_wait, NULL, fake_ship, NULL };
static moy_banded_t host_banded;

void moy_glass_host_banded_init(int nfbs, int overlap, int has_kick) {
    host_log_n = 0;
    host_log[0] = '\0';
    host_kick_err = 0;
    moy_banded_init(&host_banded, has_kick ? &fake_ops : &fake_ops_nokick, nfbs,
                    overlap != 0);
}

int moy_glass_host_banded_present(void) {
    return moy_banded_present(&host_banded);
}

int moy_glass_host_banded_fence(void) {
    return moy_banded_fence(&host_banded);
}

int moy_glass_host_banded_back(void) {
    return host_banded.back;
}

int moy_glass_host_banded_last(void) {
    return moy_banded_last(&host_banded);
}

int moy_glass_host_banded_overlap(void) {
    return host_banded.overlap;
}

void moy_glass_host_kick_err(int e) {
    host_kick_err = e;
}

// The log so far, then cleared.
const char *moy_glass_host_log(void) {
    static char out[sizeof(host_log)];
    memcpy(out, host_log, host_log_n + 1u);
    host_log_n = 0;
    host_log[0] = '\0';
    return out;
}
