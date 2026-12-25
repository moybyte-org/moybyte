// moy_kmem_who: who made each block of internal SRAM (moy_kmem.h, THE
// SPLITTERS). ESP-IDF calls the two hooks below after every allocation and
// before every free, a driver's own and FreeRTOS's included
// (CONFIG_HEAP_USE_HOOKS). Until a test asks (moy_kmem_who_start) they read
// one pointer and return.
#include "moy_platform.h"
#include "moy_kmem.h"

#if defined(MOY_ON_BOARD) && CONFIG_HEAP_USE_HOOKS && defined(MOY_HAS_PSRAM)
#include <stdio.h>
#include <string.h>

#include "esp_attr.h"
#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "esp_private/cache_utils.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#if CONFIG_IDF_TARGET_ARCH_XTENSA
#include "esp_debug_helpers.h"
#endif

// The blocks alive at once, a power of two. Past three quarters a new one is
// counted, not named.
#define WHO_BITS 8
#define WHO_MAX (1u << WHO_BITS)
#define WHO_CALLS 8

typedef struct {
    uintptr_t at;               // 0: an empty slot
    uint32_t size, ms, call[WHO_CALLS];
    char task[12];
} who_t;

static who_t *s_who;
static uint32_t s_n, s_lost;
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;

static inline uint32_t home(uintptr_t a) {
    return ((uint32_t)(a >> 2) * 2654435761u) >> (32 - WHO_BITS);
}

static inline uint32_t slot_of(uintptr_t a) {
    uint32_t i = home(a);
    while (s_who[i].at != 0u && s_who[i].at != a) {
        i = (i + 1u) % WHO_MAX;
    }
    return i;
}

// The return addresses above the hook, the nearest first.
static void calls(uint32_t out[WHO_CALLS]) {
    int n = 0;
#if CONFIG_IDF_TARGET_ARCH_XTENSA
    esp_backtrace_frame_t f;
    esp_backtrace_get_start(&f.pc, &f.sp, &f.next_pc);
    while (n < WHO_CALLS && f.next_pc != 0u && esp_backtrace_get_next_frame(&f)) {
        out[n++] = f.pc;
    }
#else
    // No frame pointer: the words of the stack that follow a call instruction
    // of the image. A stale one can stand among them.
    extern char _iram_text_start[], _iram_text_end[], _instruction_reserved_start[],
        _instruction_reserved_end[];
    const uint32_t *sp = __builtin_frame_address(0);
    for (int i = 0; i < 160 && n < WHO_CALLS; i++) {
        uint32_t ra = sp[i];
        bool text = (ra > (uint32_t)_iram_text_start + 4u && ra < (uint32_t)_iram_text_end)
                    || (ra > (uint32_t)_instruction_reserved_start + 4u
                        && ra < (uint32_t)_instruction_reserved_end);
        if (!text || (ra & 1u) != 0u) {
            continue;
        }
        const uint16_t *at = (const uint16_t *)ra;
        uint32_t w = at[-2] | ((uint32_t)at[-1] << 16);
        bool call = (w & 0xfffu) == 0x0efu || (w & 0xfffu) == 0x0e7u        // jal ra, jalr ra
                    || ((at[-1] & 0xf07fu) == 0x9002u && (at[-1] & 0x0f80u) != 0u); // c.jalr
        if (call) {
            out[n++] = ra;
        }
    }
#endif
    while (n < WHO_CALLS) {
        out[n++] = 0u;
    }
}

// Whether the hooks may touch the table: it is in PSRAM, behind the cache.
static inline IRAM_ATTR bool may(const void *p) {
    return s_who != NULL && p != NULL && esp_ptr_internal(p) && !xPortInIsrContext()
           && spi_flash_cache_enabled();
}

static __attribute__((noinline)) void made(void *p, size_t size) {
    who_t w = {.at = (uintptr_t)p, .size = (uint32_t)size,
               .ms = (uint32_t)(moy_now_us() / 1000)};
    calls(w.call);
    if (xTaskGetSchedulerState() != taskSCHEDULER_NOT_STARTED) {
        strlcpy(w.task, pcTaskGetName(NULL), sizeof(w.task));
    }
    portENTER_CRITICAL(&s_mux);
    if (s_n >= WHO_MAX * 3u / 4u) {
        s_lost++;
    } else {
        uint32_t i = slot_of(w.at);
        s_n += s_who[i].at == 0u;
        s_who[i] = w;
    }
    portEXIT_CRITICAL(&s_mux);
}

static __attribute__((noinline)) void gone(void *p) {
    portENTER_CRITICAL(&s_mux);
    uint32_t i = slot_of((uintptr_t)p);
    if (s_who[i].at != 0u) {
        // The run after the hole moves back over it where its home allows.
        for (uint32_t j = (i + 1u) % WHO_MAX; s_who[j].at != 0u; j = (j + 1u) % WHO_MAX) {
            if (((j - home(s_who[j].at)) % WHO_MAX) >= ((j - i) % WHO_MAX)) {
                s_who[i] = s_who[j];
                i = j;
            }
        }
        s_who[i].at = 0u;
        s_n--;
    }
    portEXIT_CRITICAL(&s_mux);
}

// Internal SRAM holds these two alone: a block made or freed with the cache off
// goes unrecorded.
IRAM_ATTR void esp_heap_trace_alloc_hook(void *p, size_t size, uint32_t caps) {
    (void)caps;
    if (may(p)) {
        made(p, size);
    }
}

IRAM_ATTR void esp_heap_trace_free_hook(void *p) {
    if (may(p)) {
        gone(p);
    }
}

int moy_kmem_who_start(void) {
    if (s_who == NULL) {
        who_t *t = moy_kalloc(WHO_MAX * sizeof(who_t), MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
        portENTER_CRITICAL(&s_mux);
        s_who = t;
        portEXIT_CRITICAL(&s_mux);
    }
    return s_who != NULL ? 1 : 0;
}

#define SPLITS 24
#define SPLIT_NAMES 4
typedef struct {
    uint32_t below, above, n, bytes;
    who_t by[SPLIT_NAMES];
} split_t;
typedef struct {
    intptr_t heap;
    uint32_t below;             // the last free block's bytes in this heap, 0 none
    bool old;                   // the run since it holds a block made before the start
    uint32_t n;                 // of `s`; the one being gathered stands past them
    split_t s[SPLITS + 1];
} splits_t;

static bool split_block(walker_heap_into_t heap, walker_block_info_t blk, void *user) {
    splits_t *w = user;
    split_t *r = &w->s[w->n];
    if (heap.start != w->heap) {
        w->heap = heap.start;
        w->below = 0u;
        w->old = false;
        memset(r, 0, sizeof(*r));
    }
    if (!blk.used) {
        if (blk.size < MOY_KMEM_SPLIT_FREE) {
            return true;
        }
        if (w->below != 0u && !w->old && r->n != 0u && w->n < SPLITS) {
            r->below = w->below;
            r->above = (uint32_t)blk.size;
            r = &w->s[++w->n];
        }
        w->below = (uint32_t)blk.size;
        w->old = false;
        memset(r, 0, sizeof(*r));
        return true;
    }
    uint32_t i = slot_of((uintptr_t)blk.ptr);
    if (s_who[i].at == 0u) {
        w->old = true;
        return true;
    }
    if (r->n < SPLIT_NAMES) {
        r->by[r->n] = s_who[i];
    }
    r->n++;
    r->bytes += (uint32_t)blk.size;
    return true;
}

int moy_kmem_splitters(const char *tag) {
    splits_t *w = s_who != NULL ? moy_kalloc(sizeof(splits_t), MOY_LIFE_BRIEF,
                                             MOY_KMEM_PSRAM | MOY_KMEM_ZERO) : NULL;
    if (w == NULL) {
        return -1;
    }
    heap_caps_walk(MALLOC_CAP_INTERNAL, split_block, w);
    int n = (int)w->n;
    for (int i = 0; i < n; i++) {
        const split_t *s = &w->s[i];
        printf("SPLIT %s %d free %u %u by %u %u\n", tag, i, (unsigned)s->below, (unsigned)s->above,
               (unsigned)s->n, (unsigned)s->bytes);
        for (uint32_t k = 0; k < s->n && k < SPLIT_NAMES; k++) {
            const who_t *b = &s->by[k];
            printf("SPLIT %s %d block 0x%08x %u ms %u task %s calls", tag, i, (unsigned)b->at,
                   (unsigned)b->size, (unsigned)b->ms, b->task[0] != '\0' ? b->task : "-");
            for (int c = 0; c < WHO_CALLS; c++) {
                printf(" 0x%08x", (unsigned)b->call[c]);
            }
            printf("\n");
        }
    }
    printf("SPLIT %s alive %u lost %u\n", tag, (unsigned)s_n, (unsigned)s_lost);
    fflush(stdout);
    moy_kfree(w);
    return n;
}

#else

int moy_kmem_who_start(void) {
    return -1;
}

int moy_kmem_splitters(const char *tag) {
    (void)tag;
    return -1;
}
#endif
