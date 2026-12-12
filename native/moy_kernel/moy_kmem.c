// moy_kmem: the board's half of the one allocator (moy_kmem.h has the rule).

#include "moy_kmem.h"

#include <string.h>

#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "freertos/FreeRTOS.h"
#include "moy_kernel.h"

#ifdef MOY_HAS_PSRAM
#define PSRAM_CAPS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)
#else
#define PSRAM_CAPS MALLOC_CAP_8BIT       // no PSRAM: the one internal heap (moy_platform.h)
#endif

// THE SITES: every block this allocator gave that lies in internal SRAM, and
// every PSRAM one of at least SITE_PSRAM_MIN bytes, by the code that asked
// for it (its call's return address as the core saved it: an S3's carries its
// call's window size in its top two bits, which `tools/board.py BOARD sram`
// and `psram` clear to name it), so the dev channel's `sram` names the
// kernel's share of internal SRAM by its owners and `psram` the large PSRAM
// blocks (moy_kmem_sites), and the heap walk names each block it lists
// (moy_kmem_site_of). A table in PSRAM, made at the first such block; a board
// with no PSRAM keeps none. A block past the table's room is counted by size
// alone, under return address 0.
#ifdef MOY_HAS_PSRAM
#define SITES 512
#define SITE_PSRAM_MIN 2048u
typedef struct {
    void *p;
    uint32_t ra, n;
} site_t;
static site_t *s_sites;
static uint32_t s_spill[2];             // [0] internal, [1] PSRAM
static portMUX_TYPE s_sites_mux = portMUX_INITIALIZER_UNLOCKED;

// Which of the two a block is counted under; -1 for a block the table skips
// (a small PSRAM block, the kernel pool's among them).
static int site_kind(void *p, uint32_t n) {
    if (esp_ptr_internal(p)) {
        return 0;
    }
    return n >= SITE_PSRAM_MIN ? 1 : -1;
}

static void site_put(void *p, void *ra, size_t want) {
    if (p == NULL || (!esp_ptr_internal(p) && want < SITE_PSRAM_MIN)) {
        return;
    }
    if (s_sites == NULL) {
        site_t *t = heap_caps_calloc(SITES, sizeof(site_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (t == NULL) {
            return;
        }
        portENTER_CRITICAL_SAFE(&s_sites_mux);
        if (s_sites == NULL) {
            s_sites = t;
            t = NULL;
        }
        portEXIT_CRITICAL_SAFE(&s_sites_mux);
        heap_caps_free(t);
    }
    uint32_t n = (uint32_t)heap_caps_get_allocated_size(p);
    int kind = site_kind(p, n);
    if (kind < 0) {
        return;
    }
    portENTER_CRITICAL_SAFE(&s_sites_mux);
    int i = 0;
    while (i < SITES && s_sites[i].p != NULL) {
        i++;
    }
    if (i < SITES) {
        s_sites[i] = (site_t){ p, (uint32_t)ra, n };
    } else {
        s_spill[kind] += n;
    }
    portEXIT_CRITICAL_SAFE(&s_sites_mux);
}

static void site_drop(void *p) {
    if (p == NULL || s_sites == NULL) {
        return;
    }
    uint32_t n = (uint32_t)heap_caps_get_allocated_size(p);
    int kind = site_kind(p, n);
    if (kind < 0) {
        return;
    }
    portENTER_CRITICAL_SAFE(&s_sites_mux);
    int i = 0;
    while (i < SITES && s_sites[i].p != p) {
        i++;
    }
    if (i < SITES) {
        s_sites[i].p = NULL;
    } else if (s_spill[kind] >= n) {
        s_spill[kind] -= n;
    }
    portEXIT_CRITICAL_SAFE(&s_sites_mux);
}

// A row whose block the heap no longer holds was freed past moy_kfree (a
// plain free() of a moy_kalloc block): the walk finds it gone, and it goes.
static bool site_seen(walker_heap_into_t heap, walker_block_info_t b, void *seen) {
    (void)heap;
    for (int i = 0; b.used && i < SITES; i++) {
        if (s_sites[i].p == b.ptr) {
            ((uint8_t *)seen)[i] = 1;
        }
    }
    return true;
}

int moy_kmem_sites(moy_kmem_site_t *out, int max, int psram) {
    int k = 0;
    if (s_sites == NULL) {
        return 0;
    }
    uint8_t *seen = heap_caps_calloc(SITES, 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (seen == NULL) {
        return 0;
    }
    heap_caps_walk(psram ? MALLOC_CAP_SPIRAM : MALLOC_CAP_INTERNAL, site_seen, seen);
    portENTER_CRITICAL_SAFE(&s_sites_mux);
    for (int i = 0; i < SITES; i++) {
        void *p = s_sites[i].p;
        if (p == NULL || esp_ptr_internal(p) == (psram != 0)) {
            continue;
        }
        if (!seen[i]) {
            s_sites[i].p = NULL;
            continue;
        }
        int j = 0;
        while (j < k && out[j].ra != s_sites[i].ra) {
            j++;
        }
        if (j == k) {
            if (k == max) {
                continue;
            }
            out[k++] = (moy_kmem_site_t){ s_sites[i].ra, 0, 0 };
        }
        out[j].bytes += s_sites[i].n;
        out[j].blocks++;
    }
    uint32_t spill = s_spill[psram ? 1 : 0];
    if (spill > 0 && k < max) {
        out[k++] = (moy_kmem_site_t){ 0, spill, 0 };
    }
    portEXIT_CRITICAL_SAFE(&s_sites_mux);
    heap_caps_free(seen);
    return k;
}

uint32_t moy_kmem_site_of(const void *p) {
    uint32_t ra = 0;
    if (s_sites == NULL || p == NULL) {
        return 0;
    }
    portENTER_CRITICAL_SAFE(&s_sites_mux);
    for (int i = 0; i < SITES; i++) {
        if (s_sites[i].p == p) {
            ra = s_sites[i].ra;
            break;
        }
    }
    portEXIT_CRITICAL_SAFE(&s_sites_mux);
    return ra;
}
#else
#define site_put(p, ra, want) ((void)(p), (void)(ra), (void)(want))
#define site_drop(p) ((void)(p))
int moy_kmem_sites(moy_kmem_site_t *out, int max, int psram) {
    (void)out, (void)max, (void)psram;
    return -1;
}

uint32_t moy_kmem_site_of(const void *p) {
    (void)p;
    return 0;
}
#endif

static void *kalloc(size_t n, unsigned flags);

void *moy_kalloc(size_t n, unsigned flags) {
    void *p = kalloc(n, flags);
    site_put(p, __builtin_return_address(0), n);
    return p;
}

static void *kalloc(size_t n, unsigned flags) {
    void *p = NULL;
    if (flags & MOY_KMEM_SMALL) {
        p = moy_kpool_alloc(n);
        if (p != NULL) {
            return p;
        }
    }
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

void *moy_krealloc(void *p, size_t n, unsigned flags) {
    uint32_t dma = (flags & MOY_KMEM_DMA) ? MALLOC_CAP_DMA : 0u;
    site_drop(p);
    void *q;
    if (flags & MOY_KMEM_PSRAM) {
        q = heap_caps_realloc(p, n, PSRAM_CAPS | dma);
    } else if (flags & MOY_KMEM_INTERNAL) {
        q = heap_caps_realloc(p, n, MOY_KMEM_SRAM_CAPS | dma);
    } else {
        q = realloc(p, n);
    }
    // a failed realloc leaves `p` as it was, its site unknown from here on
    site_put(q != NULL ? q : p, __builtin_return_address(0), n);
    return q;
}

void moy_kfree(void *p) {
    if (p == NULL || moy_kpool_free(p)) {
        return;
    }
    site_drop(p);
    heap_caps_free(p);
}

// THE HIGH END (#112). TLSF cuts a block from the low end of the free block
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

void *moy_kmem_high_hold(size_t n) {
    #ifdef MOY_HAS_PSRAM
    size_t largest = heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
    if (n == 0u || largest < n + HIGH_MARGIN(n) + HIGH_MIN) {
        return NULL;
    }
    void **hold = heap_caps_malloc(largest - n - HIGH_MARGIN(n), HIGH_CAPS);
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
