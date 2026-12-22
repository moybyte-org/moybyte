// moy_pages: big PSRAM blocks made of scattered 64 KB pages (#363).
//
// THE WINDOW. A board with PSRAM and an MMU registers, at boot, a run of
// addresses after the PSRAM heap's (MOY_PAGES_WINDOW_KIB in its
// mpconfigboard.h; moy_pages_boot). A block of MOY_PAGES_MIN bytes or more
// is pages: runs of 64 KB-aligned memory taken from the ordinary heap, as
// long as the heap has them and as few as it can give, mapped side by side
// in the window. Every run is whole pages but the last, which ends where the
// block does: its last page is mapped whole and the rest of that page stays
// the heap's, so a block costs the heap its bytes and no rounding. The block is contiguous to whoever holds it, the CPU and every DMA
// engine alike (they reach PSRAM through the same MMU), and a heap cut into
// pieces gives one as long as the pieces add up. Free gives the runs back to
// the heap, so nothing is set aside: a block nobody holds is heap again.
//
// THE CACHE RULES. The caches are keyed by address, so one page under two
// addresses has two sets of lines. A run's lines under its heap address are
// dropped before it is mapped (an earlier owner's dirty line would land on
// it later), the window's after it is mapped, and the window's again before
// it is unmapped: a block's contents go with it, never written back.
//
// THE TAIL. The heap writes into the last word of a block it handed out now
// and then (the next block's link), so a run is its bytes plus one cache
// line nothing reads through the window. A block's bytes are whole cache
// lines (MOY_PAGES_LINE), so the window's lines and the heap's never share
// a line of a shared page.
//
// Everything here but the platform (`moy_pages_ops_t`; the boards' is
// moy_pages_esp.c) is portable C, tested on the host against a fake page
// table (tests/test_moy_pages.py).

#ifndef MOY_PAGES_H
#define MOY_PAGES_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MOY_PAGE (64u * 1024u)
#define MOY_PAGES_MIN (256u * 1024u)    // a smaller block stays a heap block
#define MOY_PAGES_LINE (128u)           // the widest cache line (the P4's L2)
#define MOY_PAGES_MAX (512u)            // the window's pages at most (32 MB)
#define MOY_PAGES_RUNS (16u)            // a block of more runs than this is refused
#define MOY_PAGES_BLOCKS (48u)          // blocks held at once

typedef struct {
    // A run: 64 KB-aligned memory for `bytes` (whole cache lines) and the
    // tail, in a heap block of its own; NULL where the heap has none. What
    // it returns is the run's handle, which every other op takes: the
    // platform's word, never dereferenced here.
    void *(*run_alloc)(size_t bytes);
    void (*run_free)(void *run);
    // The heap's largest free block.
    size_t (*largest)(void);
    // The bytes of whole pages its free blocks could give as runs, each
    // block's alignment, tail and size-class rounding left out, counting
    // only the `pieces` blocks that give the most.
    size_t (*room)(uint32_t pieces);
    // The physical page numbers of the pages a run's `bytes` touch, the
    // lines of those bytes under its heap address dropped (no further: the
    // rest of a last page is the heap's).
    void (*take)(void *run, size_t bytes, uint32_t *phys);
    // Window pages from `va` on mapped to `phys`, the window's lines there
    // dropped after; and unmapped, its lines dropped before.
    void (*map)(uintptr_t va, const uint32_t *phys, uint32_t n);
    void (*unmap)(uintptr_t va, uint32_t n);
    // A run cut to `bytes` (whole cache lines) and the tail where it stands,
    // the rest the heap's again. NULL where the heap would move it: no block
    // is cut.
    void (*run_trim)(void *run, size_t bytes);
    // The window's lines over `bytes` from `va` dropped, unwritten.
    void (*forget)(uintptr_t va, size_t bytes);
    // A block's record: small, made and freed with the block.
    void *(*meta_alloc)(size_t bytes);
    void (*meta_free)(void *p);
    void (*lock)(void);
    void (*unlock)(void);
    // The heap bytes the block behind a run of `bytes` holds: its bytes, its
    // tail and whatever of the block lies in front of its first page.
    size_t (*run_held)(void *run, size_t bytes);
} moy_pages_ops_t;

typedef struct {
    uint32_t window;     // the window's pages; 0: this board has none
    uint32_t used;       // pages mapped now
    uint32_t longest;    // the longest run of free window pages
    uint32_t blocks;     // blocks held now
    uint32_t runs;       // heap runs they are made of
    uint32_t peak;       // the most pages mapped at once
    uint32_t made;       // blocks made since boot
    uint32_t refused;    // blocks the window or the heap had no room for
} moy_pages_stats_t;

// The window at `base`, `pages` long (at most MOY_PAGES_MAX); 0 on success.
int moy_pages_init(const moy_pages_ops_t *ops, uintptr_t base, uint32_t pages);
// Forget the window and every block's record (the host's tests).
void moy_pages_reset(void);

// True where a block of `n` bytes is made of pages on a board with a window.
bool moy_pages_wants(size_t n);
// The size from which a block is pages: MOY_PAGES_MIN, or 0 on a board with
// no window (every block one piece of the heap).
size_t moy_pages_from(void);
// A block of `n` bytes made of pages, its contents undefined; NULL where it
// is not wanted (moy_pages_wants) or there is no room.
void *moy_pages_alloc(size_t n);
// Grows the block that starts at `p` to `n` bytes where it stands: more
// heap runs mapped after its pages, the bytes it held kept (the new ones
// undefined). True where the block now holds `n` bytes (a smaller `n`
// included); false, and the block as it was, for any other pointer, a block
// whose bytes end inside a page (its last page is shared with the heap),
// window pages after it that are taken, or a heap without the pages.
bool moy_pages_grow(void *p, size_t n);
// Cuts the block that starts at `p` to `n` bytes where it stands: its
// pages past them unmapped, the window's lines past them dropped unwritten,
// its runs past them given back and the run they end in trimmed. True where
// the block now holds `n` bytes; false, and the block as it was, for any
// other pointer, an `n` past its bytes, or a heap that trims no run.
// A cut block whose bytes end inside a page grows no more.
bool moy_pages_cut(void *p, size_t n);
// Frees `p` and returns true if it is a block of pages; false (and nothing
// done) for any other pointer.
bool moy_pages_free(void *p);
// The window's addresses, [lo, hi), both 0 where there is none: read by
// code that runs with the caches off (the PSRAM pointer check's wrap).
extern uintptr_t moy_pages_lo, moy_pages_hi;
// The bytes a block of pages could be made of now: the whole pages the
// heap's MOY_PAGES_RUNS free blocks that hold the most hold (moy_pages_ops_t's
// `room`; a block of more runs is refused), at most the window's longest
// free run; 0 where there is no window. A walk of the heap: for a
// decision about a load, not a frame.
size_t moy_pages_room(void);
// True for an address inside the window.
bool moy_pages_owns(const void *p);
// The heap bytes the block of pages at `p` holds while it lives: each of
// its runs' heap blocks whole, so a run's tail and the front a plain run
// keeps before its first page (moy_pages_esp.c, THE RUN'S BLOCK) are counted
// with its bytes. 0 for any other pointer. What the block costs the heap's
// free bytes, which the ledger reads as a cache's bytes (moy_mem.h's
// `held`).
size_t moy_pages_held(const void *p);
void moy_pages_stats(moy_pages_stats_t *out);

// The board's window, registered at boot (moy_pages_esp.c); a build with
// none leaves it out.
void moy_pages_boot(void);

#endif
