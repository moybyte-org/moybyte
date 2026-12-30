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

// THE TOP. A run is a heap block of its own that starts on a page, cut from the
// high end of a free block (heap_caps_aligned_alloc_top,
// patches/esp_heap_aligned_alloc_top.patch). The heap cuts every other block
// from the low end: left to that, the layers and gc areas sat among the small
// blocks made after them, and each left a hole between those when it went. A
// run is asked at its size class's whole step first, the sizes the heap hands
// out: a P4 layer cut to the byte leaves room before the next for a shelf
// cover, which then parts the free space when both go.
#if defined(HEAP_CAPS_HAS_ALIGNED_ALLOC_TOP)
static size_t pg_up(size_t n) {
    size_t step = n >= 32u ? ((size_t)1u << (31 - __builtin_clz(n))) / 32u : 1u;
    return (n + step - 1u) / step * step;
}

static void *pg_run_alloc(size_t bytes) {
    size_t want = bytes + PG_TAIL;
    void *run = heap_caps_aligned_alloc_top(MOY_PAGE, pg_up(want), MALLOC_CAP_SPIRAM);
    return run ? run : heap_caps_aligned_alloc_top(MOY_PAGE, want, MALLOC_CAP_SPIRAM);
}
#elif CONFIG_HEAP_POISONING_DISABLED
#error "ESP-IDF without heap_caps_aligned_alloc_top: the board's build.sh calls moybyte_patch_heap_alloc_top"
#else
static void *pg_run_alloc(size_t bytes) {
    return heap_caps_aligned_alloc(MOY_PAGE, bytes + PG_TAIL, MALLOC_CAP_SPIRAM);
}
#endif

static void pg_run_free(void *run) {
    heap_caps_free(run);
}

// What a run's block takes of the heap, its class's step with it.
static size_t pg_run_held(void *run, size_t bytes) {
    (void)bytes;
    return heap_caps_get_allocated_size(run);
}

static size_t pg_largest(void) {
    return heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
}

// A free block's whole pages a run could take: from its first page boundary
// (a front the heap can keep below it, PG_FRONT) to its end less the tail.
#define PG_FRONT 16u

typedef struct {
    uint32_t n;
    size_t top[MOY_PAGES_RUNS];         // the most a block gives, most first
} pg_room_t;

static void pg_room_block(void *ptr, size_t size, void *user) {
    pg_room_t *r = user;
    uintptr_t at = (uintptr_t)ptr;
    size_t lost = (at % MOY_PAGE == 0u ? 0u : PG_FRONT + MOY_PAGE - 1u
                   - (at + PG_FRONT - 1u) % MOY_PAGE) + PG_TAIL;
    if (size > lost) {
        size_t give = (size - lost) / MOY_PAGE * MOY_PAGE;
        for (uint32_t k = 0; k < r->n; k++) {
            if (give > r->top[k]) {
                size_t t = r->top[k];
                r->top[k] = give;
                give = t;
            }
        }
    }
}

#if !defined(HEAP_CAPS_HAS_ALIGNED_ALLOC_TOP)
static bool pg_room_walk(walker_heap_into_t heap, walker_block_info_t b, void *user) {
    (void)heap;
    if (!b.used) {
        pg_room_block(b.ptr, b.size, user);
    }
    return true;
}
#endif

static size_t pg_room(uint32_t pieces) {
    pg_room_t r = { pieces < MOY_PAGES_RUNS ? pieces : MOY_PAGES_RUNS, { 0 } };
#if defined(HEAP_CAPS_HAS_ALIGNED_ALLOC_TOP)
    heap_caps_walk_free(MALLOC_CAP_SPIRAM, MOY_PAGE, pg_room_block, &r);
#else
    heap_caps_walk(MALLOC_CAP_SPIRAM, pg_room_walk, &r);
#endif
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
    void *kept = heap_caps_realloc(run, bytes + PG_TAIL, MALLOC_CAP_SPIRAM);
    assert(kept == run);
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
    pg_forget, pg_meta_alloc, pg_meta_free, pg_lock, pg_unlock, pg_run_held,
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
