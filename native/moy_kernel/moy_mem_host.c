// The PSRAM ledger off a board (moy_mem.h): its heap is the C library's, and
// a test stands in a board's PSRAM with a fake heap of that many bytes
// (moy_mem_host_fake), as moy_share_use stands in a board's line. Never in
// an image.

#ifndef MOY_ON_BOARD

#define _POSIX_C_SOURCE 200112L       // posix_memalign

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_kmem.h"
#include "moy_kmem_late.h"
#include "moy_mem.h"

void moy_mem_host_remake(const moy_mem_ops_t *ops, uint32_t entries);
bool moy_mem_host_locked(void);

#define HOST_ENTRIES 4096u

static void *libc_alloc(size_t n, size_t align, unsigned flags) {
    void *p = NULL;
    if (align > sizeof(void *)) {
        if (posix_memalign(&p, align, n) != 0) {
            return NULL;
        }
    } else {
        p = malloc(n);
    }
    if (p != NULL && (flags & MOY_KMEM_ZERO)) {
        memset(p, 0, n);
    }
    return p;
}

static void libc_free(void *p) {
    free(p);
}

static bool never_internal(const void *p) {
    (void)p;
    return false;
}

static const moy_mem_ops_t LIBC = { libc_alloc, libc_free, NULL, NULL, never_internal, NULL,
                                    NULL, NULL, NULL };

const moy_mem_ops_t *moy_mem_platform(uint32_t *entries) {
    *entries = HOST_ENTRIES;
    return &LIBC;
}

// THE FAKE HEAP: `size` bytes, whose largest free block is what the test
// set (moy_mem_host_fake_largest) or else all that is free. A MOY_KMEM_PAGES
// take of the window's smallest block or more (moy_mem_host_fake_pages; 0:
// no window) needs only that many bytes free. A block shrinks where it
// stands and never grows. A call into it under the ledger's lock is counted
// (moy_mem_host_fake_read). A block of pages takes `front` bytes of the heap
// beside its own (moy_mem_host_fake_front; 0: none), as a board's run keeps
// what lies before its first page.
typedef union {
    struct {
        size_t n, front;
        bool paged;
    } b;
    long double align;          // what follows the header is aligned as malloc's
} fake_hdr_t;

static struct {
    size_t size, used, largest, pages_from, scatter, front;
    uint32_t allocs, frees, locked, pages;
} F;

static size_t fake_free(void) {
    return F.size - F.used;
}

static size_t fake_largest(void) {
    size_t f = fake_free();
    return F.largest != 0u && F.largest < f ? F.largest : f;
}

static size_t fake_page_room(void) {
    size_t f = fake_free();
    return f > F.scatter ? f - F.scatter : 0u;
}

static void *fake_alloc(size_t n, size_t align, unsigned flags) {
    (void)align;
    F.locked += moy_mem_host_locked() ? 1u : 0u;
    bool pages = (flags & (MOY_KMEM_PAGES | MOY_KMEM_SPILL)) && F.pages_from != 0u
        && n >= F.pages_from && ((flags & MOY_KMEM_PAGES) || n > fake_largest());
    size_t front = pages ? F.front : 0u;
    if (n + front > (pages ? fake_page_room() : fake_largest())) {
        return NULL;
    }
    fake_hdr_t *h = libc_alloc(sizeof(fake_hdr_t) + n, 0u, flags);
    if (h == NULL) {
        return NULL;
    }
    h->b.n = n;
    h->b.front = front;
    h->b.paged = pages;
    F.used += n + front;
    F.allocs++;
    F.pages += pages ? 1u : 0u;
    return h + 1;
}

static void fake_release(void *p) {
    F.locked += moy_mem_host_locked() ? 1u : 0u;
    fake_hdr_t *h = (fake_hdr_t *)p - 1;
    F.used -= h->b.n + h->b.front;
    F.frees++;
    free(h);
}

static void *fake_resize(void *p, size_t n) {
    F.locked += moy_mem_host_locked() ? 1u : 0u;
    fake_hdr_t *h = (fake_hdr_t *)p - 1;
    if (n > h->b.n) {
        return NULL;
    }
    F.used -= h->b.n - n;
    h->b.n = n;
    return p;
}

static bool fake_paged(const void *p) {
    return ((const fake_hdr_t *)p - 1)->b.paged;
}

static size_t fake_held(const void *p, size_t n) {
    return n + ((const fake_hdr_t *)p - 1)->b.front;
}

static const moy_mem_ops_t FAKE = { fake_alloc, fake_release, fake_free, fake_largest,
                                    never_internal, fake_resize, fake_paged, fake_page_room,
                                    fake_held };

// The ledger made again over a fake heap of `size` bytes and a table of
// `entries`; 0 bytes: over the C library again, as the host runs.
void moy_mem_host_fake(uint32_t size, uint32_t entries) {
    moy_mem_host_remake(NULL, 0u);      // the old fake's blocks go back to it first
    memset(&F, 0, sizeof F);
    F.size = size;
    if (size != 0u) {
        moy_mem_host_remake(&FAKE, entries);
    }
}

void moy_mem_host_fake_largest(uint32_t largest) {
    F.largest = largest;
}

void moy_mem_host_fake_pages(uint32_t from) {
    F.pages_from = from;
}

// `bytes` of the fake heap's free bytes in pieces smaller than a page, which
// no block of pages can use (0: none).
void moy_mem_host_fake_scatter(uint32_t bytes) {
    F.scatter = bytes;
}

// The heap bytes each block of pages made from now takes beside its own (0:
// none), which `held` reads back with them.
void moy_mem_host_fake_front(uint32_t bytes) {
    F.front = bytes;
}

// [used, allocs, frees, calls under the lock, blocks made as pages]
void moy_mem_host_fake_read(uint32_t out[5]) {
    out[0] = (uint32_t)F.used;
    out[1] = F.allocs;
    out[2] = F.frees;
    out[3] = F.locked;
    out[4] = F.pages;
}

// THE REGION's rule and THE MARK's table (moy_kmem.h, moy_kmem_late.h), as
// a board keeps them, for the host's tests (test_mem_ledger.py).
bool moy_mem_host_route(uint32_t n, uint32_t life, uint32_t flags) {
    return moy_kmem_route(n, (moy_life_t)life, flags);
}

static late_table_t *s_late;

void moy_mem_host_late(uint32_t slots) {
    free(s_late);
    s_late = NULL;
    if (slots != 0u && (s_late = malloc(late_bytes(slots))) != NULL) {
        late_init(s_late, slots);
    }
}

void moy_mem_host_late_add(uintptr_t addr, uint32_t ra, uint32_t bytes, uint32_t life) {
    if (s_late != NULL && late_kept((moy_life_t)life)) {
        late_add(s_late, (const void *)addr, ra, bytes, (moy_life_t)life);
    }
}

void moy_mem_host_late_del(uintptr_t addr) {
    if (s_late != NULL) {
        late_del(s_late, (const void *)addr);
    }
}

// THE LATE CHECK (moy_kmem.h): the mark set (a console's first frame) or
// taken back (a test's own), and the check every MOY_LIFE_BOARD call makes.
static bool s_marked;

void moy_mem_host_mark(bool on) {
    s_marked = on;
}

#ifndef __EMSCRIPTEN__
void moy_kmem_host_board(const char *file, const char *func, size_t n) {
    if (!s_marked) {
        return;
    }
    const char *base = strrchr(file, '/');
    base = base != NULL ? base + 1 : file;
    if (late_site_listed(base, func)) {
        return;
    }
    fprintf(stderr,
            "THE LATE CHECK: a MOY_LIFE_BOARD block of %zu B made after the mark by %s:%s, "
            "a site moy_kmem_late.h's MOY_KMEM_LATE_SITES does not list. A block that "
            "lasts is made at the start; one made later is KEPT or RUN, or listed with "
            "why (native/moy_kernel/memory_lifetimes_2026-12.md).\n",
            n, base, func);
    fflush(stderr);
    abort();
}
#endif

// A MOY_LIFE_BOARD block of `n` bytes made here and given back: the check's
// own test (test_mem_ledger.py), from a site the list never names.
void moy_mem_host_board_take(uint32_t n) {
    moy_kfree(moy_kalloc(n, MOY_LIFE_BOARD, MOY_KMEM_PSRAM));
}

bool moy_mem_host_late_listed(const char *file, const char *func) {
    return late_site_listed(file, func);
}

int moy_mem_host_late_list(moy_kmem_late_row_t *out, int max, uint32_t *lost) {
    *lost = 0u;
    return s_late != NULL ? late_list(s_late, out, max, lost) : -1;
}

// The booked block at `p` as moy_mem_each gives it: its bytes and whether the
// ledger may drop it. 0 where none is booked there.
typedef struct { uintptr_t p; uint32_t *out; int found; } block_at_t;
static void block_at(const moy_mem_block_t *b, void *ctx) {
    block_at_t *q = ctx;
    if (b->addr == q->p) {
        q->out[0] = b->bytes;
        q->out[1] = b->spare;
        q->found = 1;
    }
}

int moy_mem_host_block(const void *p, uint32_t out[2]) {
    block_at_t q = { (uintptr_t)p, out, 0 };
    moy_mem_each(block_at, &q);
    return q.found;
}

#ifdef MOY_HOST_GC_GROWS
// An area of the board model's split heap (Makefile's MP_PLAT_ALLOC_HEAP);
// with MOY_GC_TRACE in the environment each is a line on stderr.
void *moy_host_heap_alloc(size_t n) {
    if (getenv("MOY_GC_TRACE") != NULL) {
        fprintf(stderr, "GROWTH %u\n", (unsigned)n);
    }
    return malloc(n);
}

// THE GC HEAP'S ROOM in the boards' object model (gc_get_max_new_split,
// py/gc.h; Makefile's UNIX_MP_R32_CFLAGS): what one growth of its split heap
// may take. The environment's MOY_GC_ROOM in bytes, read once; none where it
// is unset, so the heap stays the one `-X heapsize` made.
size_t gc_get_max_new_split(void);
size_t gc_get_max_new_split(void) {
    static long room = -1;
    if (room < 0) {
        const char *s = getenv("MOY_GC_ROOM");
        room = s != NULL ? atol(s) : 0;
        room = room > 0 ? room : 0;
    }
    return (size_t)room;
}
#endif

#endif
