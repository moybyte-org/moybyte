// moy_pages_esp: the boards' window (moy_pages.h) -- the addresses
// registered at boot, MMU entries written directly, the caches by range.
//
// Registering: esp_mmu_map() with ESP_MMU_MMAP_FLAG_PADDR_SHARED over the
// first window's worth of PSRAM puts the addresses in ESP-IDF's own list, so
// no later mapping is handed them; its entries are then made invalid, and a
// block's pages written over them. The PSRAM heap is mapped the same way
// (esp_psram.c: a reserved block, then mmu_hal_map_region).
//
// Writing an entry nobody reads needs neither the caches stopped nor the
// other core stalled, which is what esp_mmu_map() does on every call. On the
// P4 an entry is an index/content register pair, written under a spinlock,
// directly: mmu_ll_write_entry() reads the flash encryption's eFuse on every
// entry. On the S3 an entry is a word of the table.
//
// IDF's PSRAM pointer check (esp_psram_check_ptr_addr, behind
// esp_ptr_external_ram() and esp_ptr_dma_ext_capable()) knows only the
// heap's addresses, and the PPA driver refuses an out buffer it does not
// know; the link wraps it (micropython.cmake) so the window is PSRAM to
// every driver. Every caller is in esp_memory_utils.c, another object file,
// so the wrap reaches them all.

#include "py/mpconfig.h"
#include "sdkconfig.h"

#include "moy_pages.h"

#if CONFIG_SPIRAM

#include <assert.h>
#include <stdio.h>

#include "esp_attr.h"

bool __real_esp_psram_check_ptr_addr(const void *p);

bool IRAM_ATTR __wrap_esp_psram_check_ptr_addr(const void *p) {
    uintptr_t a = (uintptr_t)p;
    return (a >= moy_pages_lo && a < moy_pages_hi) || __real_esp_psram_check_ptr_addr(p);
}

#endif

#if defined(MOY_PAGES_WINDOW_KIB) && CONFIG_SPIRAM

#include "esp_cache.h"
#include "esp_heap_caps.h"
#include "esp_mmu_map.h"
#include "esp_psram.h"
#include "freertos/FreeRTOS.h"
#include "hal/mmu_ll.h"
#include "moy_kmem.h"
#include "moy_mem.h"
#include "moy_platform.h"
#include "soc/ext_mem_defs.h"

#if CONFIG_IDF_TARGET_ESP32P4
#define PG_MMU MMU_LL_PSRAM_MMU_ID
#define PG_VALID_MASK SOC_MMU_PSRAM_VALID_VAL_MASK
#else
#define PG_MMU 0
#define PG_VALID_MASK SOC_MMU_VALID_VAL_MASK
#endif

// The run's tail: the cache line the heap may write into (moy_pages.h).
#define PG_TAIL 128u
#define PG_HOLD 16u                     // entries written under one hold of the spinlock

static portMUX_TYPE s_mmu = portMUX_INITIALIZER_UNLOCKED;
static moy_mutex_t s_lock = MOY_MUTEX_INIT;
#if CONFIG_IDF_TARGET_ESP32P4
static uint32_t s_entry_flags;
#endif

// A run is taken from the TOP of the largest free block, or from a smaller
// block it fits: the heap hands out a block's low end and keeps its high end
// free, so a run asked for plainly sits at the bottom of the largest block,
// what the console allocates next lands right above it, and the run's pages
// given back leave a hole under that rather than joining the free space. So
// pads first take the largest block's bottom, all but what the heap needs to
// place the run aligned (pg_fit), and go once the run has its place. The
// heap rounds a request up to its size class's step (1/32 of its power of
// two), so a pad is cut down to a whole step, or it would take the bytes the
// run was to come from; what a step leaves above the run is padded again,
// until less than PG_PAD_LEAST would be. The pads are held for those few
// allocations, while another core allocates (wifi, audio, the flush) and the
// gc may grow: so a pad is taken only where the ledger's floor
// (moy_mem_heap_floor, the reserve and a growth step) stays free beside it
// and the run, and a run the floor leaves no whole pad for lands where the
// heap puts it. A pad cut down to the floor would only split the block
// under the run, not lift the run to its top.
#define PG_PAD_LEAST (16u * 1024u)
#define PG_PADS 6

static size_t pg_step(size_t n) {
    size_t top = 1u;
    while (top <= n / 2u) {
        top <<= 1;
    }
    return top >= 32u ? top / 32u : 1u;
}

// THE RUN'S BLOCK. A run is a heap block asked plainly, a page more than its
// bytes, its tail and PG_HEAD: its pages start at the first page boundary at
// least PG_HEAD into the block, the block's own address is kept in the word
// under that boundary (run_free and run_trim reach the block through it), and
// what lies past the run's tail is given back at once. A plain block needs a
// page more than the run; the heap's aligned allocation (tlsf_memalign_offs)
// would ask for the request, the alignment and a header rounded up to the
// alignment, two pages more, a page of every free block's lost. The front,
// under a page, stays the run's until it goes: no small block settles
// against the run there, to part the free space when the run is given back.
#define PG_HEAD 16u

static void **pg_base(void *run) {
    return (void **)((uint8_t *)run - sizeof(void *));
}

// The plain request for `want` bytes on a page boundary.
static size_t pg_ask(size_t want) {
    return want + MOY_PAGE + PG_HEAD;
}

// The free block the heap needs for `want` bytes on a page boundary: the
// plain request, up to its size class's step.
static size_t pg_fit(size_t want) {
    size_t n = pg_ask(want);
    size_t st = pg_step(n);
    return (n + st - 1u) / st * st;
}

static void *pg_run_alloc(size_t bytes) {
    size_t want = bytes + PG_TAIL;
    void *pad[PG_PADS];
    int np = 0;
    size_t fit = pg_fit(want), floor = moy_mem_heap_floor();
    while (np < PG_PADS) {
        size_t big = heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
        size_t free = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
        if (big < fit + PG_PAD_LEAST || free < fit + floor + PG_PAD_LEAST) {
            break;
        }
        size_t p = big - fit;
        p -= p % pg_step(p);
        if (p < PG_PAD_LEAST || p > free - fit - floor
            || (pad[np] = heap_caps_malloc(p, MALLOC_CAP_SPIRAM)) == NULL) {
            break;
        }
        np++;
    }
    uint8_t *block = heap_caps_malloc(pg_ask(want), MALLOC_CAP_SPIRAM);
    while (np > 0) {
        heap_caps_free(pad[--np]);
    }
    if (block == NULL) {
        return NULL;
    }
    uint8_t *run = (uint8_t *)(((uintptr_t)block + PG_HEAD + MOY_PAGE - 1u)
                               & ~(uintptr_t)(MOY_PAGE - 1u));
    *pg_base(run) = block;
    #if !CONFIG_HEAP_POISONING_COMPREHENSIVE
    // TLSF trims a shrinking block in place (pg_run_trim's note).
    void *kept = heap_caps_realloc(block, (size_t)(run - block) + want, MALLOC_CAP_SPIRAM);
    assert(kept == block);
    (void)kept;
    #endif
    return run;
}

static void pg_run_free(void *run) {
    heap_caps_free(*pg_base(run));
}

static size_t pg_largest(void) {
    return heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
}

// A free block's whole pages a run could take: the heap rounds a request
// up to its size class's step before it looks (pg_step), and the run's block
// is a page more than its pages, its tail and PG_HEAD (THE RUN'S BLOCK).
typedef struct {
    uint32_t n;
    size_t top[MOY_PAGES_RUNS];         // the most a block gives, most first
} pg_room_t;

static bool pg_room_block(walker_heap_into_t heap, walker_block_info_t b, void *user) {
    (void)heap;
    pg_room_t *r = user;
    size_t lost = pg_step(b.size) + pg_ask(PG_TAIL);
    if (!b.used && b.size > lost) {
        size_t give = (b.size - lost) / MOY_PAGE * MOY_PAGE;
        for (uint32_t k = 0; k < r->n; k++) {
            if (give > r->top[k]) {
                size_t t = r->top[k];
                r->top[k] = give;
                give = t;
            }
        }
    }
    return true;
}

static size_t pg_room(uint32_t pieces) {
    pg_room_t r = { pieces < MOY_PAGES_RUNS ? pieces : MOY_PAGES_RUNS, { 0 } };
    heap_caps_walk(MALLOC_CAP_SPIRAM, pg_room_block, &r);
    size_t n = 0;
    for (uint32_t k = 0; k < r.n; k++) {
        n += r.top[k];
    }
    return n;
}

static void pg_take(void *run, size_t bytes, uint32_t *phys) {
    uint32_t n = (uint32_t)((bytes + MOY_PAGE - 1u) / MOY_PAGE);
    uint32_t id = mmu_ll_get_entry_id(PG_MMU, (uint32_t)(uintptr_t)run);
    for (uint32_t i = 0; i < n; i += PG_HOLD) {
        portENTER_CRITICAL(&s_mmu);
        for (uint32_t k = i; k < n && k < i + PG_HOLD; k++) {
            phys[k] = mmu_ll_read_entry(PG_MMU, id + k) & PG_VALID_MASK;
        }
        portEXIT_CRITICAL(&s_mmu);
    }
    esp_cache_msync(run, bytes, ESP_CACHE_MSYNC_FLAG_DIR_M2C);
}

static void pg_map(uintptr_t va, const uint32_t *phys, uint32_t n) {
    uint32_t id = mmu_ll_get_entry_id(PG_MMU, (uint32_t)va);
    for (uint32_t i = 0; i < n; i += PG_HOLD) {
        portENTER_CRITICAL(&s_mmu);
        for (uint32_t k = i; k < n && k < i + PG_HOLD; k++) {
#if CONFIG_IDF_TARGET_ESP32P4
            REG_WRITE(SPI_MEM_S_MMU_ITEM_INDEX_REG, id + k);
            REG_WRITE(SPI_MEM_S_MMU_ITEM_CONTENT_REG, phys[k] | s_entry_flags);
#else
            mmu_ll_write_entry(PG_MMU, id + k, phys[k], MMU_TARGET_PSRAM0);
#endif
        }
        portEXIT_CRITICAL(&s_mmu);
    }
    esp_cache_msync((void *)va, (size_t)n * MOY_PAGE, ESP_CACHE_MSYNC_FLAG_DIR_M2C);
}

static void pg_unmap(uintptr_t va, uint32_t n) {
    esp_cache_msync((void *)va, (size_t)n * MOY_PAGE, ESP_CACHE_MSYNC_FLAG_DIR_M2C);
    uint32_t id = mmu_ll_get_entry_id(PG_MMU, (uint32_t)va);
    for (uint32_t i = 0; i < n; i += PG_HOLD) {
        portENTER_CRITICAL(&s_mmu);
        for (uint32_t k = i; k < n && k < i + PG_HOLD; k++) {
            mmu_ll_set_entry_invalid(PG_MMU, id + k);
        }
        portEXIT_CRITICAL(&s_mmu);
    }
}

#if !CONFIG_HEAP_POISONING_COMPREHENSIVE
// TLSF trims a shrinking block in place (tlsf_realloc's block_trim_used);
// comprehensive poisoning moves every block it reallocates, so there no run
// is trimmed (s_ops' run_trim is NULL).
static void pg_run_trim(void *run, size_t bytes) {
    uint8_t *block = *pg_base(run);
    void *kept = heap_caps_realloc(block, (size_t)((uint8_t *)run - block) + bytes + PG_TAIL,
                                   MALLOC_CAP_SPIRAM);
    assert(kept == block);
    (void)kept;
}
#endif

static void pg_forget(uintptr_t va, size_t bytes) {
    esp_cache_msync((void *)va, bytes, ESP_CACHE_MSYNC_FLAG_DIR_M2C);
}

static void *pg_meta_alloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK);
}

static void pg_meta_free(void *p) {
    moy_kfree(p);
}

static void pg_lock(void) {
    moy_mutex_lock(&s_lock);
}

static void pg_unlock(void) {
    moy_mutex_unlock(&s_lock);
}

static const moy_pages_ops_t s_ops = {
    pg_run_alloc, pg_run_free, pg_largest, pg_room, pg_take, pg_map, pg_unmap,
#if CONFIG_HEAP_POISONING_COMPREHENSIVE
    NULL,
#else
    pg_run_trim,
#endif
    pg_forget, pg_meta_alloc, pg_meta_free, pg_lock, pg_unlock,
};

// From app_main, before the VM: its stack is internal, which esp_mmu_map()
// needs (it stops the caches).
void moy_pages_boot(void) {
    size_t want = (size_t)MOY_PAGES_WINDOW_KIB * 1024u;
    size_t psram = esp_psram_get_size();
    want = want < psram ? want : psram;
    want -= want % MOY_PAGE;
    if (want > (size_t)MOY_PAGES_MAX * MOY_PAGE) {
        want = (size_t)MOY_PAGES_MAX * MOY_PAGE;
    }
    void *base = NULL;
    if (want == 0
        || esp_mmu_map(0, want, MMU_TARGET_PSRAM0, MMU_MEM_CAP_READ | MMU_MEM_CAP_WRITE
                       | MMU_MEM_CAP_8BIT | MMU_MEM_CAP_32BIT, ESP_MMU_MMAP_FLAG_PADDR_SHARED,
                       &base) != ESP_OK) {
        printf("Moybyte pages: no window of %u KB\n", (unsigned)(want / 1024u));
        return;
    }
#if CONFIG_IDF_TARGET_ESP32P4
    s_entry_flags = SOC_MMU_PSRAM_VALID | SOC_MMU_ACCESS_PSRAM
                    | (mmu_ll_cache_encryption_enabled() ? SOC_MMU_PSRAM_SENSITIVE : 0u);
#endif
    pg_unmap((uintptr_t)base, (uint32_t)(want / MOY_PAGE));
    moy_pages_init(&s_ops, (uintptr_t)base, (uint32_t)(want / MOY_PAGE));
}

#endif
