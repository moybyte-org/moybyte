// moy_kmem: the board's half of the one allocator (moy_kmem.h has the rule).

#include "moy_kmem.h"

#include <assert.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "freertos/FreeRTOS.h"
#include "moy_kernel.h"
#include "moy_kmem_late.h"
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
    if (esp_ptr_internal((const void *)b->addr) == (s->psram != 0)
        || (s->psram == 2 && moy_kpool_size((const void *)b->addr) != 0u)) {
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
        // a row's block outlives the take: KEPT (moy_kmem.h, THE REGION)
        void *p = moy_kmem_route(n, MOY_LIFE_KEPT, flags) ? moy_kpool_alloc(n) : NULL;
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
// comprehensive poisoning, which moves every block it reallocates. A block of
// the region stays as it is: heap_caps would cut it as the PSRAM heap's.
static void *ledger_resize(void *p, size_t n) {
    if (moy_pages_owns != NULL && moy_pages_owns(p)) {
        return moy_pages_cut(p, n) || moy_pages_grow(p, n) ? p : NULL;
    }
    if (moy_kpool_size(p) != 0u) {
        return NULL;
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


// THE MARK's table (moy_kmem_late.h), made by moy_kmem_mark: NULL before it.
static late_table_t *s_late;

// The block of `n` for `life` (moy_kmem.h, THE REGION), booked and, after the
// mark, kept in its table under `ra`.
static void *take(size_t n, moy_life_t life, unsigned flags, void *ra) {
    void *p = moy_kmem_route(n, life, flags) ? moy_kpool_alloc(n) : NULL;
    if (p == NULL) {
        p = kalloc(n, flags);
        book(p, n, ra);
    }
    if (s_late != NULL && p != NULL && late_kept(life)) {
        late_add(s_late, p, (uint32_t)(uintptr_t)ra, n, life);
    }
    return p;
}

// The caller's address is read first: GCC may split the body into a part of
// its own, where the return address is this function's.
void *moy_kalloc(size_t n, moy_life_t life, unsigned flags) {
    void *ra = __builtin_return_address(0);
    return life != 0 ? take(n, life, flags, ra) : NULL;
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
// booked as moy_kalloc books a new one. A block of the region moves: to the
// region again where THE REGION's rule sends its new size there, else to the
// heaps the flags name. NULL is a new block, as moy_kalloc makes it.
void *moy_krealloc(void *p, size_t n, moy_life_t life, unsigned flags) {
    void *at = __builtin_return_address(0);
    if (life == 0) {
        return NULL;
    }
    if (p == NULL) {
        return take(n, life, flags, at);
    }
    size_t pooled = moy_kpool_size(p);
    if (pooled != 0u) {
        void *q = take(n, life, flags & ~MOY_KMEM_ZERO, at);
        if (q != NULL) {
            memcpy(q, p, pooled < n ? pooled : n);
            if (s_late != NULL) {
                late_del(s_late, p);
            }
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
        book(q, n, at);
    }
    if (s_late != NULL) {
        late_del(s_late, p);
        if (late_kept(life)) {
            late_add(s_late, q, (uint32_t)(uintptr_t)at, n, life);
        }
    }
    return q;
}

void moy_kfree(void *p) {
    if (p == NULL) {
        return;
    }
    if (s_late != NULL) {
        late_del(s_late, p);
    }
    if (moy_kpool_free(p)) {
        return;
    }
    (void)moy_mem_unbook(p);
    heap_caps_free(p);
}

// THE MARK (moy_kmem.h): its table in PSRAM, or the one internal heap where
// there is none; a board where it cannot be made keeps none (moy_kmem_late
// says -1, as before the mark).
#ifdef MOY_HAS_PSRAM
#define LATE_SLOTS 256u
#else
#define LATE_SLOTS 32u
#endif

void moy_kmem_mark(void) {
    if (s_late != NULL) {
        return;
    }
    late_table_t *t = kalloc(late_bytes(LATE_SLOTS), MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE);
    if (t != NULL) {
        late_init(t, LATE_SLOTS);
        s_late = t;
    }
}

int moy_kmem_late(moy_kmem_late_row_t *out, int max, uint32_t *lost) {
    *lost = 0u;
    return s_late != NULL ? late_list(s_late, out, max, lost) : -1;
}

// THE HIGH END (#386). TLSF cuts a block from the low end of the free block
// it picks, and serves a small request from the smallest free block that
// fits. A run's big blocks made the plain way sit at the low end of PSRAM's
// largest free block, and a small block another task makes while the run
// lives (a service's Lua state growing, say) is cut from what is left above
// them; when the run ends its bytes come back below that small block and the
// free space above it stays a second piece (Doom on the T-Deck: largest free
// block 4.85 MB at the idle desk, 2.36 MB after one run and for good).
//
// The hold takes the low part of the largest free block, all but the run's
// `n` bytes and THE MARGIN, so the run's blocks are cut from its high end.
// It asks a size that is its own class's start (high_fit, rounded down): a
// size inside a class is served as that class's next boundary, up to a
// thirty-second of it more (half a megabyte past 16 MB), which on a P4's
// 20 MB block took the whole window and left the run's pool no room.
// THE MARGIN is what TLSF's size classes ask beyond `n` (a request is served
// from a block at least its class's next boundary, a thirty-second of its
// size above it) and room for the run's own small blocks while it starts.
// Once the run's blocks are made, the cap takes what is left of the margin
// above them, and the hold goes back: the free space below the run is whole
// again, and a small block made while the run lives lands there, at its low
// end, or in another hole -- never between the run and its free space, which
// the run's end gives back with the cap in one piece. A heap whose largest
// block has no such room, or a board with no PSRAM, takes no hold, and the
// run is made the plain way.
//
// The cap is a chain, each piece's first word the next's address. A piece
// TLSF can serve from the free block is its size class's start, up to a
// thirty-second short of it, and a tail left free at the window's top was
// the smallest free block there was: a service's Lua threads, made while
// Doom ran, were cut from it, outlived the run, and parted the window's top
// from the rest (the `heapwalk run` trace, 2026-12-12). So the cap takes
// piece after piece until no free block of HIGH_TAIL bytes is left in the
// window.
#define HIGH_MARGIN(n) ((n) / 16u + 64u * 1024u)
#define HIGH_MIN (256u * 1024u)
#define HIGH_CAPS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)
#define HIGH_TAIL 16u
#define HIGH_PIECES 8

#ifdef MOY_HAS_PSRAM
// What TLSF serves from a free block of `size` bytes: its size class's
// start (tlsf_fit_size), a thirty-second step below a power of two, a word
// for a small block.
static size_t high_fit(size_t size) {
    size_t step = ((size_t)1u << (31 - __builtin_clz((unsigned)size))) / 32u;
    if (step < 4u) {
        step = 4u;              // a small block's classes: its word-aligned sizes
    }
    return size & ~(step - 1u);
}
#endif

void *moy_kmem_high_hold(size_t n) {
    #ifdef MOY_HAS_PSRAM
    size_t largest = heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
    if (n == 0u || largest < n + HIGH_MARGIN(n) + HIGH_MIN) {
        return NULL;
    }
    void **hold = heap_caps_malloc(high_fit(largest - n - HIGH_MARGIN(n)), HIGH_CAPS);
    if (hold != NULL) {
        *hold = NULL;           // a chain of one: moy_kmem_high_release gives it back
    }
    return hold;
    #else
    (void)n;
    return NULL;
    #endif
}

#ifdef MOY_HAS_PSRAM
// The free block highest in [lo, hi): what is left of the margin above the
// run's blocks.
typedef struct {
    uintptr_t lo, hi, at;
    size_t size;
} high_rest_t;

static bool high_rest(walker_heap_into_t heap, walker_block_info_t b, void *user) {
    (void)heap;
    high_rest_t *r = user;
    uintptr_t at = (uintptr_t)b.ptr;
    if (!b.used && at >= r->lo && at < r->hi && at > r->at) {
        r->at = at;
        r->size = b.size;
    }
    return true;
}

// The last run's window, [lo, hi): what `heapwalk run` walks.
static uintptr_t s_high_lo, s_high_hi;
#endif

void moy_kmem_high_window(uintptr_t *lo, uintptr_t *hi) {
    #ifdef MOY_HAS_PSRAM
    *lo = s_high_lo;
    *hi = s_high_hi;
    #else
    *lo = *hi = 0u;
    #endif
}

void *moy_kmem_high_cap(void *hold, size_t n) {
    #ifdef MOY_HAS_PSRAM
    if (hold == NULL) {
        return NULL;
    }
    uintptr_t lo = (uintptr_t)hold + heap_caps_get_allocated_size(hold);
    uintptr_t hi = lo + n + HIGH_MARGIN(n);
    s_high_lo = lo;
    s_high_hi = hi;
    void *caps = NULL;
    for (int k = 0; k < HIGH_PIECES; k++) {
        high_rest_t r = {lo, hi, 0u, 0u};
        heap_caps_walk(MALLOC_CAP_SPIRAM, high_rest, &r);
        if (r.at == 0u || r.size < HIGH_TAIL) {
            break;
        }
        void *cap = heap_caps_malloc(high_fit(r.size), HIGH_CAPS);
        // Another block of that class may have served it: no cap there.
        if (cap != NULL && ((uintptr_t)cap < lo || (uintptr_t)cap >= hi)) {
            heap_caps_free(cap);
            cap = NULL;
        }
        if (cap == NULL) {
            break;
        }
        *(void **)cap = caps;
        caps = cap;
    }
    heap_caps_free(hold);
    return caps;
    #else
    (void)hold;
    (void)n;
    return NULL;
    #endif
}

void moy_kmem_high_release(void *cap) {
    while (cap != NULL) {
        void *next = *(void **)cap;
        heap_caps_free(cap);
        cap = next;
    }
}

#define SRAM_DMA_CAPS (MOY_KMEM_SRAM_CAPS | MALLOC_CAP_DMA)

uint32_t moy_kmem_sram_free(void) {
    return (uint32_t)heap_caps_get_free_size(SRAM_DMA_CAPS);
}

// The pieces' table is a block made at the lever's first use, so an image
// whose tests never pull it holds no static DRAM for it (the C3's pin,
// firmware/esp32c3_zero/board.toml).
#define HOLD_PIECES 16
static void **s_hold;

uint32_t moy_kmem_sram_hold(uint32_t n) {
    if (s_hold == NULL) {
        s_hold = kalloc(HOLD_PIECES * sizeof(void *), MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE
                                                      | MOY_KMEM_ZERO);
        if (s_hold == NULL) {
            return 0u;
        }
    }
    for (int i = 0; i < HOLD_PIECES; i++) {
        moy_kfree(s_hold[i]);
        s_hold[i] = NULL;
    }
    uint32_t held = 0;
    for (int i = 0; i < HOLD_PIECES && held < n; i++) {
        size_t big = heap_caps_get_largest_free_block(SRAM_DMA_CAPS);
        size_t want = n - held < big ? n - held : big;
        if (want < 64u
            || (s_hold[i] = moy_kalloc(want, MOY_LIFE_KEPT, MOY_KMEM_INTERNAL | MOY_KMEM_DMA)) == NULL) {
            break;
        }
        held += (uint32_t)want;
    }
    return held;
}
