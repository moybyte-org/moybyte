// moy_kmem: the board's half of the one allocator (moy_kmem.h has the rule).

#include "moy_kmem.h"

#include <assert.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "freertos/FreeRTOS.h"
#include "moy_kernel.h"
#include "moy_mem.h"

#ifdef MOY_HAS_PSRAM
#define PSRAM_CAPS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)
#else
#define PSRAM_CAPS MALLOC_CAP_8BIT       // no PSRAM: the one internal heap (moy_platform.h)
#endif

// THE SITES are the PSRAM ledger's block table (moy_mem.h): moy_kalloc books
// every block it gives that lies in internal SRAM to no row, and every PSRAM
// one of MOY_MEM_ROW_MIN bytes or more to the KERNEL row, under the return
// address of the call that asked (as the core saved it: an S3's carries its
// call's window size in its top two bits, which `tools/board.py BOARD sram`
// and `psram` clear to name it). So the dev channel's `sram` names the
// kernel's share of internal SRAM by its owners and `psram` every booked
// PSRAM block (moy_kmem_sites), and the heap walk names each block it lists
// (moy_kmem_site_of). A board with no PSRAM keeps no table.
static bool booked(void *p, size_t n) {
#ifdef MOY_HAS_PSRAM
    return esp_ptr_internal(p) || n >= MOY_MEM_ROW_MIN;
#else
    (void)p, (void)n;
    return false;
#endif
}

static void book(void *p, size_t n, void *ra) {
    if (p != NULL && booked(p, n)) {
        (void)moy_mem_book(esp_ptr_internal(p) ? 0u : moy_mem_kind_row(MOY_MEM_KERNEL), p, n,
                           (uint32_t)(uintptr_t)ra);
    }
}

typedef struct {
    moy_kmem_site_t *out;
    int max, k, psram;
} sites_t;

static void site_add(const moy_mem_block_t *b, void *ctx) {
    sites_t *s = ctx;
    if (esp_ptr_internal((const void *)b->addr) == (s->psram != 0)) {
        return;
    }
    int j = 0;
    while (j < s->k && s->out[j].ra != b->ra) {
        j++;
    }
    if (j == s->k) {
        if (s->k == s->max) {
            return;
        }
        s->out[s->k++] = (moy_kmem_site_t){ b->ra, 0, 0 };
    }
    s->out[j].bytes += b->bytes;
    s->out[j].blocks++;
}

int moy_kmem_sites(moy_kmem_site_t *out, int max, int psram) {
#ifdef MOY_HAS_PSRAM
    sites_t s = { out, max, 0, psram };
    moy_mem_each(site_add, &s);
    return s.k;
#else
    (void)out, (void)max, (void)psram, (void)site_add;
    return -1;
#endif
}

uint32_t moy_kmem_site_of(const void *p) {
    return moy_mem_ra_of(p);
}

// THE PAGES (native/moy_pages/moy_pages.h): weak, for an image without the
// module.
void *moy_pages_alloc(size_t n);
bool moy_pages_free(void *p);
bool moy_pages_owns(const void *p);
bool moy_pages_grow(void *p, size_t n);
bool moy_pages_cut(void *p, size_t n);
size_t moy_pages_room(void);
#pragma weak moy_pages_alloc
#pragma weak moy_pages_free
#pragma weak moy_pages_owns
#pragma weak moy_pages_grow
#pragma weak moy_pages_cut
#pragma weak moy_pages_room

// THE LEDGER'S HEAP: moy_kalloc's placement, the small-block pool included,
// with an alignment, pages for MOY_KMEM_PAGES, and the PSRAM heap's readings.
// The table is sized for PSRAM over MOY_MEM_ROW_MIN.
static void *kalloc(size_t n, unsigned flags);

// The kernel's small-block pool (moy_kernel.h): a lasting table of any size,
// a small block up to MOY_KPOOL_MAX. NULL: not asked, or no room.
static void *kpool(size_t n, unsigned flags) {
    return (flags & MOY_KMEM_LASTING) ? moy_kpool_alloc_lasting(n)
           : (flags & MOY_KMEM_SMALL) ? moy_kpool_alloc(n) : NULL;
}

static void *ledger_alloc(size_t n, size_t align, unsigned flags) {
    if ((flags & MOY_KMEM_PAGES) && moy_pages_alloc != NULL) {
        void *p = moy_pages_alloc(n);
        if (p != NULL) {
            if (flags & MOY_KMEM_ZERO) {
                memset(p, 0, n);
            }
            return p;
        }
    }
    if (align <= 4u) {
        void *p = kpool(n, flags);
        return p != NULL ? p : kalloc(n, flags);
    }
    uint32_t dma = (flags & MOY_KMEM_DMA) ? MALLOC_CAP_DMA : 0u;
    uint32_t caps = (flags & MOY_KMEM_PSRAM) ? PSRAM_CAPS | dma
        : (flags & MOY_KMEM_INTERNAL) ? MOY_KMEM_SRAM_CAPS | dma : MALLOC_CAP_8BIT | dma;
    void *p = (flags & MOY_KMEM_ZERO) ? heap_caps_aligned_calloc(align, 1, n, caps)
        : heap_caps_aligned_alloc(align, n, caps);
    if (p == NULL && (flags & MOY_KMEM_SPILL) && moy_pages_alloc != NULL) {
        p = moy_pages_alloc(n);
        if (p != NULL && (flags & MOY_KMEM_ZERO)) {
            memset(p, 0, n);
        }
    }
    if (p == NULL && (flags & MOY_KMEM_PSRAM) && (flags & MOY_KMEM_INTERNAL_OK)) {
        caps = MALLOC_CAP_8BIT | dma;
        p = (flags & MOY_KMEM_ZERO) ? heap_caps_aligned_calloc(align, 1, n, caps)
            : heap_caps_aligned_alloc(align, n, caps);
    }
    return p;
}

static size_t psram_free(void) {
    return heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
}

static size_t psram_largest(void) {
    return heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
}

static bool internal(const void *p) {
    return esp_ptr_internal(p);
}

static void ledger_free(void *p) {
    if (moy_pages_free != NULL && moy_pages_free(p)) {
        return;
    }
    if (!moy_kpool_free(p)) {
        heap_caps_free(p);
    }
}

// Pages are cut or grown where they stand; a heap block only shrinks, which
// TLSF does in place (tlsf_realloc's block_trim_used), except under
// comprehensive poisoning, which moves every block it reallocates.
static void *ledger_resize(void *p, size_t n) {
    if (moy_pages_owns != NULL && moy_pages_owns(p)) {
        return moy_pages_cut(p, n) || moy_pages_grow(p, n) ? p : NULL;
    }
#if CONFIG_HEAP_POISONING_COMPREHENSIVE
    (void)n;
    return NULL;
#else
    if (n > heap_caps_get_allocated_size(p)) {
        return NULL;
    }
    void *q = heap_caps_realloc(p, n, MALLOC_CAP_8BIT);
    assert(q == p);
    return q;
#endif
}

static bool paged(const void *p) {
    return moy_pages_owns != NULL && moy_pages_owns(p);
}

static size_t page_room(void) {
    return moy_pages_room != NULL ? moy_pages_room() : 0u;
}

static const moy_mem_ops_t LEDGER_OPS = { ledger_alloc, ledger_free, psram_free,
                                          psram_largest, internal, ledger_resize, paged,
                                          page_room };

const moy_mem_ops_t *moy_mem_platform(uint32_t *entries) {
#ifdef MOY_HAS_PSRAM
    *entries = (uint32_t)(heap_caps_get_total_size(MALLOC_CAP_SPIRAM) / MOY_MEM_ROW_MIN)
               + MOY_MEM_TABLE_EXTRA;
#else
    *entries = 0u;
#endif
    return &LEDGER_OPS;
}


// The caller's address is read first: GCC may split the body after the pool
// into a part of its own, where the return address is this function's.
void *moy_kalloc(size_t n, unsigned flags) {
    void *ra = __builtin_return_address(0);
    void *p = kpool(n, flags);
    if (p == NULL) {
        p = kalloc(n, flags);
        book(p, n, ra);
    }
    return p;
}

static void *kalloc(size_t n, unsigned flags) {
    void *p = NULL;
    uint32_t dma = (flags & MOY_KMEM_DMA) ? MALLOC_CAP_DMA : 0u;
    bool zero = (flags & MOY_KMEM_ZERO) != 0u;
    if (flags & MOY_KMEM_PSRAM) {
        uint32_t caps = PSRAM_CAPS | dma;
        p = zero ? heap_caps_calloc(1, n, caps) : heap_caps_malloc(n, caps);
        if (p == NULL && ((flags & MOY_KMEM_INTERNAL_OK)
                          || ((flags & MOY_KMEM_INTERNAL_IF_NONE)
                              && heap_caps_get_total_size(MALLOC_CAP_SPIRAM) == 0))) {
            caps = MALLOC_CAP_8BIT | dma;
            p = zero ? heap_caps_calloc(1, n, caps) : heap_caps_malloc(n, caps);
        }
        return p;
    }
    if (flags & MOY_KMEM_INTERNAL) {
        uint32_t caps = MOY_KMEM_SRAM_CAPS | dma;
        return zero ? heap_caps_calloc(1, n, caps) : heap_caps_malloc(n, caps);
    }
    return zero ? calloc(1, n) : malloc(n);
}

// A block keeps its row through a move; one the ledger never booked is
// booked as moy_kalloc books a new one. A block of the small-block pool
// moves: to the pool again where MOY_KMEM_LASTING or MOY_KMEM_SMALL asks and
// it fits there, else to the heaps the flags name.
void *moy_krealloc(void *p, size_t n, unsigned flags) {
    size_t pooled = p != NULL ? moy_kpool_size(p) : 0u;
    if (pooled != 0u) {
        void *q = moy_kalloc(n, flags & ~MOY_KMEM_ZERO);
        if (q != NULL) {
            memcpy(q, p, pooled < n ? pooled : n);
            (void)moy_kpool_free(p);
        }
        return q;
    }
    uint32_t dma = (flags & MOY_KMEM_DMA) ? MALLOC_CAP_DMA : 0u;
    size_t was = p != NULL ? heap_caps_get_allocated_size(p) : 0u;
    uint32_t ra = moy_mem_ra_of(p);
    uint32_t row = moy_mem_unbook(p);
    void *q;
    if (flags & MOY_KMEM_PSRAM) {
        q = heap_caps_realloc(p, n, PSRAM_CAPS | dma);
    } else if (flags & MOY_KMEM_INTERNAL) {
        q = heap_caps_realloc(p, n, MOY_KMEM_SRAM_CAPS | dma);
    } else {
        q = realloc(p, n);
    }
    if (q == NULL) {
        if (p != NULL && (row != 0u || booked(p, was))) {
            (void)moy_mem_book(row, p, was, ra);    // a failed realloc leaves `p` as it was
        }
        return NULL;
    }
    if (row != 0u) {
        (void)moy_mem_book(row, q, n, ra);
    } else {
        book(q, n, __builtin_return_address(0));
    }
    return q;
}

void moy_kfree(void *p) {
    if (p == NULL || moy_kpool_free(p)) {
        return;
    }
    (void)moy_mem_unbook(p);
    heap_caps_free(p);
}

#define SRAM_DMA_CAPS (MOY_KMEM_SRAM_CAPS | MALLOC_CAP_DMA)

uint32_t moy_kmem_sram_free(void) {
    return (uint32_t)heap_caps_get_free_size(SRAM_DMA_CAPS);
}

#define HOLD_PIECES 16
static void *s_hold[HOLD_PIECES];

uint32_t moy_kmem_sram_hold(uint32_t n) {
    for (int i = 0; i < HOLD_PIECES; i++) {
        moy_kfree(s_hold[i]);
        s_hold[i] = NULL;
    }
    uint32_t held = 0;
    for (int i = 0; i < HOLD_PIECES && held < n; i++) {
        size_t big = heap_caps_get_largest_free_block(SRAM_DMA_CAPS);
        size_t want = n - held < big ? n - held : big;
        if (want < 64u
            || (s_hold[i] = moy_kalloc(want, MOY_KMEM_INTERNAL | MOY_KMEM_DMA)) == NULL) {
            break;
        }
        held += (uint32_t)want;
    }
    return held;
}
