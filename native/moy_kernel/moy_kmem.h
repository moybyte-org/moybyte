// moy_kmem: the one allocator for native state outside the VM's heap, its
// placement written in the call's flags (moy_kernel.h, KERNEL DATA IS PSRAM).
//
// moy_kalloc(n, flags) tries, in order:
//   MOY_KMEM_SMALL       the kernel's small-block pool (moy_kernel.h), for a
//                        block of at most MOY_KPOOL_MAX bytes that outlives
//                        the call while a VM may be up;
//   MOY_KMEM_PSRAM       PSRAM;
//   MOY_KMEM_INTERNAL    internal SRAM (alone: a latency-bound block);
// then, when PSRAM gave nothing,
//   MOY_KMEM_INTERNAL_OK any byte-addressable heap, internal first;
//   MOY_KMEM_INTERNAL_IF_NONE the same, only on a board with no PSRAM at all.
// MOY_KMEM_DMA adds DMA capability to every heap it asks, MOY_KMEM_ZERO zeroes
// the block. MOY_KMEM_PAGES, which only the PSRAM ledger's takes read
// (moy_mem.h), makes a block PSRAM pages (native/moy_pages/moy_pages.h) where
// the board has a window and the block is big enough, one heap block where
// the window has no room; MOY_KMEM_SPILL makes it one heap block first and
// pages only where the heap has no block that size, so a buffer whose reads
// are hot pays the window's mapping only when the heap is cut. With none of SMALL, PSRAM or INTERNAL (MOY_KMEM_LIBC) it is the C
// library's malloc, placed by ESP-IDF's own rule.
//
// On a board built without PSRAM (moy_platform.h's MOY_HAS_PSRAM) MOY_KMEM_PSRAM
// asks the one internal heap, so a call's flags still name the placement a
// PSRAM board gives its block. Off a board every block is the C library's,
// whatever the flags say.
// moy_kfree takes any block moy_kalloc gave, NULL included. moy_krealloc
// grows or shrinks a block in the heaps its flags name (PSRAM or INTERNAL;
// neither: the C library's), unzeroed; a block of the small-block pool moves,
// to the pool again where the flags say MOY_KMEM_SMALL and it fits there.

#ifndef MOY_KMEM_H
#define MOY_KMEM_H

#include "moy_platform.h"

#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

#define MOY_KMEM_LIBC 0x00u
#define MOY_KMEM_SMALL 0x01u
#define MOY_KMEM_PSRAM 0x02u
#define MOY_KMEM_INTERNAL 0x04u
#define MOY_KMEM_INTERNAL_OK 0x08u
#define MOY_KMEM_INTERNAL_IF_NONE 0x10u
#define MOY_KMEM_DMA 0x20u
#define MOY_KMEM_ZERO 0x40u
#define MOY_KMEM_PAGES 0x80u
#define MOY_KMEM_SPILL 0x100u

// MOY_KMEM_SRAM_CAPS: the heap caps of the internal SRAM a latency-bound block
// lives in, which MOY_KMEM_INTERNAL asks and every placement or meter of
// "internal SRAM" names. On a P4 IDF registers two more internal heaps at low
// priority (components/heap/port/esp32p4/memory_layout.c): the LP SRAM
// (RTCRAM, under CONFIG_ESP_SYSTEM_ALLOW_RTC_FAST_MEM_AS_HEAP, on the LP bus,
// uncached and slow per word) and the 8 KB SPM, and serves an INTERNAL | 8BIT
// request from them once no L2 SRAM heap has a block that fits. Every L2 SRAM
// heap is DMA-capable -- both memory types, and the internal pool PSRAM's
// start reserves (esp_psram_extram_reserve_dma_pool) -- and neither of the
// other two is, so on a P4 that cap keeps a block out of them and nothing
// else. An S3's internal heaps are one kind.
#if defined(CONFIG_IDF_TARGET_ESP32P4) && CONFIG_IDF_TARGET_ESP32P4
#define MOY_KMEM_SRAM_CAPS (MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT | MALLOC_CAP_DMA)
#else
#define MOY_KMEM_SRAM_CAPS (MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT)
#endif

// One code site's internal SRAM (or booked PSRAM blocks) from this allocator:
// `ra` the return address of its call, its bytes and blocks.
typedef struct {
    uint32_t ra, bytes, blocks;
} moy_kmem_site_t;

#ifdef MOY_ON_BOARD
// The internal SRAM moy_kalloc's blocks hold now (`psram` 0), or every PSRAM
// block the ledger booked (`psram` 1), by the site that asked (moy_kmem.c,
// THE SITES): up to `max` rows written, their count; -1 on a board that keeps
// no table (no PSRAM).
int moy_kmem_sites(moy_kmem_site_t *out, int max, int psram);
// The return address of the call that made block `p`, 0 for one the table
// does not hold.
uint32_t moy_kmem_site_of(const void *p);
void *moy_kalloc(size_t n, unsigned flags);
void *moy_krealloc(void *p, size_t n, unsigned flags);
void moy_kfree(void *p);
// THE SRAM BUDGET's reading (native/moy_play/moy_play.h): the internal
// DMA-capable heap's free bytes now, the tightest internal figure on every
// board.
uint32_t moy_kmem_sram_free(void);
// Its test lever: `n` bytes of that heap held through this allocator, in
// pieces of its largest free block (0: every piece given back); the bytes
// held.
uint32_t moy_kmem_sram_hold(uint32_t n);
// THE LANDING (moy_kmem.c): on a board without PSRAM, a free hole of
// MOY_KMEM_LANDING bytes or a little more at the foot of the internal heap's
// largest free run, kept apart from it for good by a block of a few bytes,
// where a small block made late lands instead of in the run. Made once, at the
// end of a start that has made everything it keeps; the hole's bytes, or 0 (a
// board with PSRAM, a second call, or no room).
#define MOY_KMEM_LANDING 1024u
uint32_t moy_kmem_landing(void);
// THE HIGH END (moy_kmem.c): a run about to make `n` bytes of blocks it
// holds only while it lives takes the low part of PSRAM's largest free block
// first (moy_kmem_high_hold; NULL: none taken), so those blocks are cut from
// that block's high end. Once they are made, moy_kmem_high_cap gives the
// hold back and takes what is left above them (NULL: nothing), which the run
// gives back through moy_kmem_high_release as it ends, with its blocks; a
// hold the run never capped goes back through moy_kmem_high_release too.
void *moy_kmem_high_hold(size_t n);
void *moy_kmem_high_cap(void *hold, size_t n);
void moy_kmem_high_release(void *cap);
// The last run's window, [lo, hi): the free space its blocks and its cap were
// cut from (0, 0: no run has taken a hold).
void moy_kmem_high_window(uintptr_t *lo, uintptr_t *hi);
#else
static inline void *moy_kmem_high_hold(size_t n) {
    (void)n;
    return NULL;
}

static inline void *moy_kmem_high_cap(void *hold, size_t n) {
    (void)hold;
    (void)n;
    return NULL;
}

static inline void moy_kmem_high_release(void *cap) {
    (void)cap;
}

static inline void *moy_kalloc(size_t n, unsigned flags) {
    return (flags & MOY_KMEM_ZERO) ? calloc(1, n) : malloc(n);
}

static inline void *moy_krealloc(void *p, size_t n, unsigned flags) {
    (void)flags;
    return realloc(p, n);
}

static inline void moy_kfree(void *p) {
    free(p);
}
#endif

#endif // MOY_KMEM_H
