// moy_kmem: the one allocator for native state outside the VM's heap, its
// block's lifetime and its placement written at the call (moy_kernel.h,
// KERNEL DATA IS PSRAM).
//
// THE LIFETIMES (native/moy_kernel/memory_lifetimes_2026-12.md): every call states how
// long its block lives, a moy_life_t, required and never 0 (a 0 is refused,
// NULL):
//   MOY_LIFE_BOARD  from its first use until the board restarts;
//   MOY_LIFE_KEPT   outlives the call and ends at a later event that is not a
//                   run's end (a device from open to close, a store marker);
//                   what a site is unless it is shown to be another, and what
//                   a generic allocator (a wrapper, an *_ALLOC macro) passes;
//   MOY_LIFE_RUN    from a run's start to its end;
//   MOY_LIFE_BRIEF  freed before the function that made it returns, on every
//                   path.
// tests/test_mem_ratchet.py holds every call to a literal (or its own
// function's `life`) and pins each file's BRIEF and RUN claims.
//
// THE REGION. A block that lasts stays out of the general heap: a BOARD block
// of any size, and a KEPT one of MOY_KMEM_SMALL_MAX bytes or fewer, whose
// flags ask PSRAM (not DMA, not pages) comes from the kernel's small-block
// pool (moy_kernel.h), made at the start below every VM heap area; its size
// is each board's, measured over a full suite. A block the full pool cannot
// take (a miss, moy_kernel.kpool()) comes from the heaps its flags name.
// Small kept blocks are in it because, scattered among the VM heap's areas,
// they split PSRAM's free space (#456: with BOARD alone in it the S3s' and
// the T-Deck's end psram room fell below their floors). Every other block
// goes where its flags say: a big KEPT block that really lasts, made late, is
// a residue site by name (THE GUARDS) and is retagged BOARD. A PSRAM ledger
// take (moy_mem.h) never comes from the region. moy_kmem_route says which
// (portable, so the host's tests hold it).
//
// THE MARK. moy_kmem_mark(), at the end of every board's start (the console's
// first frame, moy_kernel_boot_ok; a Zero's serving line), makes a table of
// the RUN, BRIEF and BOARD blocks made after it that are alive, each by the
// address of the call that made it (moy_kmem_late.h). At a quiescent desk no
// RUN or BRIEF block is alive (native/moy_kernel/memory_lifetimes_2026-12.md, THE
// GUARDS); a BOARD block made late is listed, as information. A board without
// PSRAM keeps no table: the C3's one internal heap has no bytes to spare for
// it (a 32-row table cost 1.7 KB at a claim, which then refused SSH).
//
// moy_kalloc(n, life, flags) tries, in order:
//   the region           for a block moy_kmem_route sends there;
//   MOY_KMEM_PSRAM       PSRAM;
//   MOY_KMEM_INTERNAL    internal SRAM (alone: a latency-bound block);
// then, when PSRAM gave nothing,
//   MOY_KMEM_INTERNAL_OK any byte-addressable heap, internal first;
//   MOY_KMEM_INTERNAL_IF_NONE the same, only on a board with no PSRAM at all.
// MOY_KMEM_DMA adds DMA capability to every heap it asks, MOY_KMEM_ZERO zeroes
// the block. MOY_KMEM_TOP, with INTERNAL, cuts the block from the high end of a
// free block (heap_caps_aligned_alloc_top, on a console whose ESP-IDF has it): a
// brief block out of the way of the lasting ones made beside it. MOY_KMEM_PAGES, which only the PSRAM ledger's takes read
// (moy_mem.h), makes a block PSRAM pages (native/moy_pages/moy_pages.h) where
// the board has a window and the block is big enough, one heap block where
// the window has no room; MOY_KMEM_SPILL makes it one heap block first and
// pages only where the heap has no block that size, so a buffer whose reads
// are hot pays the window's mapping only when the heap is cut. With neither PSRAM nor INTERNAL (MOY_KMEM_LIBC) it is the C
// library's malloc, placed by ESP-IDF's own rule.
//
// On a board built without PSRAM (moy_platform.h's MOY_HAS_PSRAM) MOY_KMEM_PSRAM
// asks the one internal heap, so a call's flags still name the placement a
// PSRAM board gives its block. Off a board every block is the C library's,
// whatever the flags say.
// moy_kfree takes any block moy_kalloc gave, NULL included, and nothing else
// does: a block of the region is not heap_caps' (tests/test_mem_ratchet.py).
// moy_krealloc
// (p, n, life, flags) grows or shrinks a block in the heaps its flags name (PSRAM or INTERNAL;
// neither: the C library's), unzeroed; a block of the region moves, to the
// region again where moy_kmem_route sends its new size there.

#ifndef MOY_KMEM_H
#define MOY_KMEM_H

#include "moy_platform.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

typedef enum {
    MOY_LIFE_BOARD = 1,
    MOY_LIFE_KEPT,
    MOY_LIFE_RUN,
    MOY_LIFE_BRIEF,
} moy_life_t;

#define MOY_KMEM_LIBC 0x00u
#define MOY_KMEM_PSRAM 0x02u
#define MOY_KMEM_INTERNAL 0x04u
#define MOY_KMEM_INTERNAL_OK 0x08u
#define MOY_KMEM_INTERNAL_IF_NONE 0x10u
#define MOY_KMEM_DMA 0x20u
#define MOY_KMEM_ZERO 0x40u
#define MOY_KMEM_PAGES 0x80u
#define MOY_KMEM_SPILL 0x100u
#define MOY_KMEM_TOP 0x200u

// Where THE REGION's rule sends a block: true for the region.
#define MOY_KMEM_SMALL_MAX 1024u

static inline bool moy_kmem_route(size_t n, moy_life_t life, unsigned flags) {
    if ((flags & (MOY_KMEM_PSRAM | MOY_KMEM_DMA | MOY_KMEM_PAGES)) != MOY_KMEM_PSRAM) {
        return false;
    }
    return life == MOY_LIFE_BOARD || (life == MOY_LIFE_KEPT && n <= MOY_KMEM_SMALL_MAX);
}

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
// `ra` the return address of its call, its bytes and blocks, and those of the
// bytes in caches nobody holds, which the ledger may drop.
typedef struct {
    uint32_t ra, bytes, blocks, spare;
} moy_kmem_site_t;

// One block THE MARK's table keeps: the return address of its call, its
// bytes and its lifetime.
typedef struct {
    uint32_t ra, bytes, life;
} moy_kmem_late_row_t;

#ifdef MOY_ON_BOARD
// The internal SRAM moy_kalloc's blocks hold now (`psram` 0), every PSRAM
// block the ledger booked (`psram` 1), or those of them outside the region
// (`psram` 2), by the site that asked (moy_kmem.c, THE SITES): up to `max`
// rows written, their count; -1 on a board that keeps no table (no PSRAM).
int moy_kmem_sites(moy_kmem_site_t *out, int max, int psram);
// THE MARK: the table of blocks made after it, made once (a second call does
// nothing). moy_kmem_reserve makes its 16 KB at the kernel's start, beside
// the other lasting blocks: made at the mark, it lay in the free run.
void moy_kmem_mark(void);
void moy_kmem_reserve(void);
// The mark's alive blocks, up to `max` rows written (moy_kmem_late.h); their
// count, -1 before the mark (or with no table). `*lost`: the blocks the full
// table could not keep, since the mark.
int moy_kmem_late(moy_kmem_late_row_t *out, int max, uint32_t *lost);
// The return address of the call that made block `p`, 0 for one the table
// does not hold.
uint32_t moy_kmem_site_of(const void *p);
void *moy_kalloc(size_t n, moy_life_t life, unsigned flags);
void *moy_krealloc(void *p, size_t n, moy_life_t life, unsigned flags);
void moy_kfree(void *p);
// A block of the ledger's zeroed where it lies, for one whose bytes must not
// reach the heap's next holder: a block of pages is written back too, since
// its free drops the window's lines unwritten (moy_pages.h, THE CACHE RULES).
void moy_kmem_scrub(void *p);
// THE SRAM BUDGET's reading (native/moy_play/moy_play.h): the internal
// DMA-capable heap's free bytes now, the tightest internal figure on every
// board.
uint32_t moy_kmem_sram_free(void);
// The least of moy_kmem_sram_free() and of its largest block, sampled every
// millisecond while `on` (each `on` starts it again): what was free at one
// moment. IDF's low-water adds each region's own least, reached at different
// moments, so it is never above this and can read far under it.
typedef struct {
    uint32_t free, block, samples;
} moy_kmem_dip_t;
bool moy_kmem_sample(bool on);
void moy_kmem_dip(moy_kmem_dip_t *out);
// The requests for internal or DMA memory the heap refused since the boot,
// whoever asked, and the last one's size and caps (0 with none).
uint32_t moy_kmem_refused(uint32_t *size, uint32_t *caps);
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
// THE SPLITTERS, a test's (moy_kmem_who.c): from moy_kmem_who_start on, each
// block of internal SRAM is recorded as it is made, by whatever code: its
// size, when, the task and the calls that made it. moy_kmem_splitters prints
// each run of such blocks, and of no older one, that stands between two free
// pieces of a heap of MOY_KMEM_SPLIT_FREE bytes or more, and answers how many
// there are. 1 started, 0 no memory; -1 (and from the other before a start) a
// board without PSRAM, whose image has no such record. The lines, `tag`
// naming the reading:
//   SPLIT tag I free BELOW ABOVE by BLOCKS BYTES
//   SPLIT tag I block ADDR SIZE ms MS task NAME calls PC...
//   SPLIT tag alive N lost N
#define MOY_KMEM_SPLIT_FREE 2048u
int moy_kmem_who_start(void);
int moy_kmem_splitters(const char *tag);
#else
// THE LATE CHECK, off a board (memory_lifetimes_2026-12.md, THE GUARDS):
// after the host's mark (moy_mem_host_mark: a console's first frame, as on a
// board), a MOY_LIFE_BOARD block comes only from a function THE LATE SITES
// list (moy_kmem_late.h); any other stops the process, naming its file and
// function. A build without the ledger's host half (moy_mem_host.c: a test's
// own harness) and a browser's build check nothing.
#if defined(__EMSCRIPTEN__)
#define MOY_KMEM_LATE_CHECK(file, func, n) ((void)(file), (void)(func), (void)(n))
#else
void moy_kmem_host_board(const char *file, const char *func, size_t n);
#pragma weak moy_kmem_host_board
#define MOY_KMEM_LATE_CHECK(file, func, n)                                                        \
    (moy_kmem_host_board != NULL ? moy_kmem_host_board((file), (func), (n)) : (void)0)
#endif
void moy_mem_host_mark(bool on);

static inline void *moy_kalloc_at(size_t n, moy_life_t life, unsigned flags, const char *file,
                                  const char *func) {
    if (life == 0) {
        return NULL;
    }
    if (life == MOY_LIFE_BOARD) {
        MOY_KMEM_LATE_CHECK(file, func, n);
    }
    return (flags & MOY_KMEM_ZERO) ? calloc(1, n) : malloc(n);
}

static inline void *moy_krealloc_at(void *p, size_t n, moy_life_t life, unsigned flags,
                                    const char *file, const char *func) {
    (void)flags;
    if (life == 0) {
        return NULL;
    }
    if (life == MOY_LIFE_BOARD) {
        MOY_KMEM_LATE_CHECK(file, func, n);
    }
    return realloc(p, n);
}

#define moy_kalloc(n, life, flags) moy_kalloc_at((n), (life), (flags), __FILE__, __func__)
#define moy_krealloc(p, n, life, flags) \
    moy_krealloc_at((p), (n), (life), (flags), __FILE__, __func__)

static inline void moy_kfree(void *p) {
    free(p);
}
#endif

#endif // MOY_KMEM_H
