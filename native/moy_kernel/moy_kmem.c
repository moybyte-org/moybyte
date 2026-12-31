// moy_kmem: the board's half of the one allocator (moy_kmem.h has the rule).

#include "moy_kmem.h"

#include <assert.h>
#include <string.h>

#include "esp_cache.h"
#include "esp_heap_caps.h"
#include "esp_heap_caps_init.h"
#include "esp_timer.h"
#include "esp_memory_utils.h"
#include "freertos/FreeRTOS.h"
#include "heap_memory_layout.h"
#include "moy_console.h"
#include "moy_kernel.h"
#include "moy_kmem_late.h"
#include "moy_mem.h"
#include "moy_netpool.h"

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
        s->out[s->k++] = (moy_kmem_site_t){ b->ra, 0, 0, 0 };
    }
    s->out[j].bytes += b->bytes;
    s->out[j].blocks++;
    s->out[j].spare += b->spare ? b->bytes : 0u;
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
size_t moy_pages_held(const void *p);
#pragma weak moy_pages_alloc
#pragma weak moy_pages_free
#pragma weak moy_pages_owns
#pragma weak moy_pages_grow
#pragma weak moy_pages_cut
#pragma weak moy_pages_room
#pragma weak moy_pages_held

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
        return kalloc(n, flags);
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
    heap_caps_free(p);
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

void moy_kmem_scrub(void *p) {
    size_t n = moy_mem_bytes_of(p);
    if (n == 0u) {
        n = p != NULL ? heap_caps_get_allocated_size(p) : 0u;
    }
    memset(p, 0, n);
#ifdef MOY_HAS_PSRAM
    if (paged(p)) {
        (void)esp_cache_msync(p, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED);
    }
#endif
}

static size_t page_room(void) {
    return moy_pages_room != NULL ? moy_pages_room() : 0u;
}

static size_t held(const void *p, size_t n) {
    return moy_pages_held != NULL ? moy_pages_held(p) : n;
}

static const moy_mem_ops_t LEDGER_OPS = { ledger_alloc, ledger_free, psram_free,
                                          psram_largest, internal, ledger_resize, paged,
                                          page_room, held };

const moy_mem_ops_t *moy_mem_platform(uint32_t *entries) {
#ifdef MOY_HAS_PSRAM
    *entries = (uint32_t)(heap_caps_get_total_size(MALLOC_CAP_SPIRAM) / MOY_MEM_ROW_MIN)
               + MOY_MEM_TABLE_EXTRA;
#else
    *entries = 0u;
#endif
    return &LEDGER_OPS;
}


// THE MARK's table (moy_kmem_late.h), set by moy_kmem_mark: NULL before it.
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
        #if defined(HEAP_CAPS_HAS_ALIGNED_ALLOC_TOP) && defined(MOY_CONSOLE)
        if (flags & MOY_KMEM_TOP) {
            p = heap_caps_aligned_alloc_top(4, n, caps);
            return p != NULL && zero ? memset(p, 0, n) : p;
        }
        #endif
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

// THE MARK (moy_kmem.h): its table in PSRAM. A board without PSRAM keeps
// none, as a board where it cannot be made: moy_kmem_late says -1, as before
// the mark.
#define LATE_SLOTS 1024u

static uint32_t s_refused, s_refused_size, s_refused_caps;

static void refused(size_t size, uint32_t caps, const char *fn) {
    (void)fn;
    if (caps & (MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA)) {
        s_refused_size = (uint32_t)size;
        s_refused_caps = caps;
        __atomic_fetch_add(&s_refused, 1u, __ATOMIC_RELAXED);
    }
}

uint32_t moy_kmem_refused(uint32_t *size, uint32_t *caps) {
    *size = s_refused_size;
    *caps = s_refused_caps;
    return __atomic_load_n(&s_refused, __ATOMIC_RELAXED);
}

#ifdef MOY_HAS_PSRAM
static late_table_t *s_late_room;       // the table before the mark
#endif

void moy_kmem_reserve(void) {
    #ifdef MOY_HAS_PSRAM
    if (s_late_room == NULL) {
        s_late_room = kalloc(late_bytes(LATE_SLOTS), MOY_KMEM_PSRAM);
    }
    #endif
}

void moy_kmem_mark(void) {
    (void)heap_caps_register_failed_alloc_callback(refused);
    #ifdef MOY_HAS_PSRAM
    if (s_late != NULL) {
        return;
    }
    moy_kmem_reserve();                 // a board whose start did not
    if (s_late_room != NULL) {
        late_init(s_late_room, LATE_SLOTS);
        s_late = s_late_room;
    }
    #endif
}

int moy_kmem_late(moy_kmem_late_row_t *out, int max, uint32_t *lost) {
    *lost = 0u;
    return s_late != NULL ? late_list(s_late, out, max, lost) : -1;
}

#define SRAM_DMA_CAPS (MOY_KMEM_SRAM_CAPS | MALLOC_CAP_DMA)

uint32_t moy_kmem_sram_free(void) {
    return (uint32_t)heap_caps_get_free_size(SRAM_DMA_CAPS);
}

static esp_timer_handle_t s_sampler;
static moy_kmem_dip_t s_dip;

// The largest block walks the free list: at each new least, and every 16 ms.
static void sample(void *arg) {
    (void)arg;
    uint32_t now = moy_kmem_sram_free();
    bool least = now < s_dip.free;
    if (least) {
        s_dip.free = now;
    }
    if (least || (s_dip.samples & 15u) == 0u) {
        uint32_t big = (uint32_t)heap_caps_get_largest_free_block(SRAM_DMA_CAPS);
        if (big < s_dip.block) {
            s_dip.block = big;
        }
    }
    s_dip.samples++;
}

bool moy_kmem_sample(bool on) {
    if (s_sampler == NULL) {
        const esp_timer_create_args_t args = { .callback = sample, .name = "moy_dip" };
        if (!on || esp_timer_create(&args, &s_sampler) != ESP_OK) {
            return !on;
        }
    }
    (void)esp_timer_stop(s_sampler);
    if (!on) {
        return true;
    }
    s_dip = (moy_kmem_dip_t){ .free = UINT32_MAX, .block = UINT32_MAX };
    return esp_timer_start_periodic(s_sampler, 1000) == ESP_OK;
}

void moy_kmem_dip(moy_kmem_dip_t *out) {
    *out = s_dip;
}

// THE LANDING. A board without PSRAM has one internal heap, whose largest free
// run is what a page, a Terminal or a service is admitted against. ESP-IDF's
// heap (TLSF) gives a block from the smallest free block that holds it, and
// once start has made everything it keeps, no free block between a few
// hundred bytes and the run is left: a small block that lasts, made later, is
// cut from the run. When a request's buffers hold the run's foot at that
// moment, the block stays in the middle of the run when they go. The WiFi
// driver makes one at a time no code chooses: each group-key rekey the access
// point sends makes the new key's block (ppInstallKey, 184 bytes), and on the
// C3 one split the run until the next reset (2026-12-19). The
// landing is a free hole of MOY_KMEM_LANDING to MOY_KMEM_LANDING + LANDING_ALIGN
// bytes cut from the run's foot, with a block of a few bytes above it that is
// never freed, so the hole never joins the run again: the smallest free block
// a late small block finds is then the hole. It is cut by taking the hole's
// bytes, then a block on the next LANDING_ALIGN boundary above them (the only
// free block with room for that alignment is the run, whose foot the hole is,
// so it lands right above the hole; the bytes between join the hole), then
// giving the hole's bytes back. Where the fence lands anywhere else, nothing is
// kept and the answer is 0.
#define LANDING_ALIGN 1024u

uint32_t moy_kmem_landing(void) {
#ifdef MOY_HAS_PSRAM
    return 0;
#else
    uint8_t *hole = heap_caps_malloc(MOY_KMEM_LANDING, SRAM_DMA_CAPS);
    uint8_t *fence = hole != NULL ? heap_caps_aligned_alloc(LANDING_ALIGN, 4u, SRAM_DMA_CAPS)
                                  : NULL;
    uint32_t cut = fence != NULL && fence > hole
                   && fence <= hole + MOY_KMEM_LANDING + LANDING_ALIGN + 64u
                       ? (uint32_t)(fence - hole) : 0u;
    heap_caps_free(hole);
    if (cut == 0u) {
        heap_caps_free(fence);
    }
    return cut;
#endif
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

#ifdef MOY_NETPOOL
// THE NET'S POOL (moy_netpool.h).
static uint32_t s_net_misses;
static size_t s_net_high;

static size_t net_used(void) {
    size_t used = heap_caps_get_total_size(MOY_NETPOOL_CAP) - heap_caps_get_free_size(MOY_NETPOOL_CAP);
    if (used > s_net_high) {
        s_net_high = used;
    }
    return used;
}

void moy_netpool_reserve(void) {
    if (heap_caps_get_total_size(MOY_NETPOOL_CAP) != 0u) {
        return;
    }
    uint8_t *p = moy_kalloc(MOY_NETPOOL_BYTES, MOY_LIFE_BOARD, MOY_KMEM_PSRAM);
    const uint32_t caps[SOC_MEMORY_TYPE_NO_PRIOS] = { MOY_NETPOOL_CAP };
    if (p != NULL
        && heap_caps_add_region_with_caps(caps, (intptr_t)p, (intptr_t)p + MOY_NETPOOL_BYTES) != ESP_OK) {
        moy_kfree(p);
    }
}

void *moy_netpool_take(size_t n, bool zero) {
    void *p = zero ? heap_caps_calloc(1, n, MOY_NETPOOL_CAP) : heap_caps_malloc(n, MOY_NETPOOL_CAP);
    if (p == NULL) {
        s_net_misses++;
    }
    (void)net_used();
    return p;
}

bool moy_netpool_stats(size_t *size, size_t *used, size_t *high, uint32_t *misses) {
    *size = heap_caps_get_total_size(MOY_NETPOOL_CAP);
    *used = net_used();
    *high = s_net_high;
    *misses = s_net_misses;
    return *size != 0u;
}
#endif
