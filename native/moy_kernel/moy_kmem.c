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

// THE SITES: every block this allocator gave that lies in internal SRAM, by
// the code that asked for it (its call's return address as the core saved
// it: an S3's carries its call's window size in its top two bits, which
// `tools/board.py BOARD sram` clears to name it), so the dev
// channel's `sram` names the kernel's share of the heap by its owners
// (moy_kmem_sites). A table in PSRAM, made at the first internal block; a
// board with no PSRAM keeps none. A block past the table's room is counted
// by size alone, under return address 0.
#ifdef MOY_HAS_PSRAM
#define SITES 160
typedef struct {
    void *p;
    uint32_t ra, n;
} site_t;
static site_t *s_sites;
static uint32_t s_spill;
static portMUX_TYPE s_sites_mux = portMUX_INITIALIZER_UNLOCKED;

static void site_put(void *p, void *ra) {
    if (p == NULL || !esp_ptr_internal(p)) {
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
    portENTER_CRITICAL_SAFE(&s_sites_mux);
    int i = 0;
    while (i < SITES && s_sites[i].p != NULL) {
        i++;
    }
    if (i < SITES) {
        s_sites[i] = (site_t){ p, (uint32_t)ra, n };
    } else {
        s_spill += n;
    }
    portEXIT_CRITICAL_SAFE(&s_sites_mux);
}

static void site_drop(void *p) {
    if (p == NULL || s_sites == NULL || !esp_ptr_internal(p)) {
        return;
    }
    uint32_t n = (uint32_t)heap_caps_get_allocated_size(p);
    portENTER_CRITICAL_SAFE(&s_sites_mux);
    int i = 0;
    while (i < SITES && s_sites[i].p != p) {
        i++;
    }
    if (i < SITES) {
        s_sites[i].p = NULL;
    } else if (s_spill >= n) {
        s_spill -= n;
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

int moy_kmem_sites(moy_kmem_site_t *out, int max) {
    int k = 0;
    if (s_sites == NULL) {
        return 0;
    }
    uint8_t seen[SITES] = { 0 };
    heap_caps_walk(MALLOC_CAP_INTERNAL, site_seen, seen);
    portENTER_CRITICAL_SAFE(&s_sites_mux);
    for (int i = 0; i < SITES; i++) {
        if (s_sites[i].p != NULL && !seen[i]) {
            s_sites[i].p = NULL;
        }
        if (s_sites[i].p == NULL) {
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
    if (s_spill > 0 && k < max) {
        out[k++] = (moy_kmem_site_t){ 0, s_spill, 0 };
    }
    portEXIT_CRITICAL_SAFE(&s_sites_mux);
    return k;
}
#else
#define site_put(p, ra) ((void)(p), (void)(ra))
#define site_drop(p) ((void)(p))
int moy_kmem_sites(moy_kmem_site_t *out, int max) {
    (void)out, (void)max;
    return -1;
}
#endif

static void *kalloc(size_t n, unsigned flags);

void *moy_kalloc(size_t n, unsigned flags) {
    void *p = kalloc(n, flags);
    site_put(p, __builtin_return_address(0));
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
    site_put(q != NULL ? q : p, __builtin_return_address(0));
    return q;
}

void moy_kfree(void *p) {
    if (p == NULL || moy_kpool_free(p)) {
        return;
    }
    site_drop(p);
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
