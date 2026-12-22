// moy_pages on the host: a fake PSRAM and its page table under the portable
// bookkeeping (tests/test_moy_pages.py). The heap is page-grained: a run of
// k pages takes k + 1, its tail landing in the page after; the heap's
// mapping is linear (a heap page's physical number is its index); the window
// is addresses only, never read or written. A run whose bytes end inside a
// page has its tail in that page.

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "moy_pages.h"

#define HEAP_BASE ((uintptr_t)0x48000000u)
#define WIN_BASE ((uintptr_t)0x4A000000u)
#define HEAP_MAX 512u

static uint8_t s_heap[HEAP_MAX];        // a page's state: 0 free, 1 a run's, 2 pinned
static uint16_t s_len[HEAP_MAX];        // a run's pages at its first, tail included
static uint32_t s_npages;
static int32_t s_table[MOY_PAGES_MAX];  // a window page's physical page, -1 unmapped
static uint32_t s_errors, s_taken, s_locked, s_forgot;

static void *h_run_alloc(size_t bytes) {
    s_errors += bytes % MOY_PAGES_LINE != 0;
    uint32_t k = (uint32_t)(bytes / MOY_PAGE) + 1u;     // the tail, in the last page or the next
    uint32_t run = 0;
    for (uint32_t i = 0; i < s_npages; i++) {
        run = s_heap[i] == 0 ? run + 1u : 0u;
        if (run == k) {
            uint32_t first = i + 1u - k;
            memset(s_heap + first, 1, k);
            s_len[first] = (uint16_t)k;
            return (void *)(HEAP_BASE + (uintptr_t)first * MOY_PAGE);
        }
    }
    return NULL;
}

static void h_run_free(void *run) {
    uint32_t first = (uint32_t)(((uintptr_t)run - HEAP_BASE) / MOY_PAGE);
    if (first >= s_npages || s_len[first] == 0) {
        s_errors++;
        return;
    }
    memset(s_heap + first, 0, s_len[first]);
    s_len[first] = 0;
}

// A run's pages, its tail's included: the fake heap is page-grained.
static size_t h_run_held(void *run, size_t bytes) {
    (void)bytes;
    uint32_t first = (uint32_t)(((uintptr_t)run - HEAP_BASE) / MOY_PAGE);
    if (first >= s_npages || s_len[first] == 0) {
        s_errors++;
        return 0;
    }
    return (size_t)s_len[first] * MOY_PAGE;
}

static size_t h_largest(void) {
    uint32_t run = 0, best = 0;
    for (uint32_t i = 0; i < s_npages; i++) {
        run = s_heap[i] == 0 ? run + 1u : 0u;
        best = run > best ? run : best;
    }
    return (size_t)best * MOY_PAGE;
}

// A free run of r pages counts r - 1: what a run takes from it, its tail in
// the last page; only the `pieces` runs that give the most count.
static size_t h_room(uint32_t pieces) {
    uint32_t top[MOY_PAGES_RUNS] = {0};
    uint32_t n = pieces < MOY_PAGES_RUNS ? pieces : MOY_PAGES_RUNS;
    uint32_t run = 0;
    for (uint32_t i = 0; i <= s_npages; i++) {
        if (i < s_npages && s_heap[i] == 0) {
            run++;
            continue;
        }
        uint32_t give = run > 1u ? run - 1u : 0u;
        for (uint32_t k = 0; k < n; k++) {
            if (give > top[k]) {
                uint32_t t = top[k];
                top[k] = give;
                give = t;
            }
        }
        run = 0;
    }
    size_t pages = 0;
    for (uint32_t k = 0; k < n; k++) {
        pages += top[k];
    }
    return pages * MOY_PAGE;
}

static void h_take(void *run, size_t bytes, uint32_t *phys) {
    uint32_t n = (uint32_t)((bytes + MOY_PAGE - 1u) / MOY_PAGE);
    uint32_t first = (uint32_t)(((uintptr_t)run - HEAP_BASE) / MOY_PAGE);
    for (uint32_t i = 0; i < n; i++) {
        phys[i] = first + i;
    }
    s_taken += n;
}

static void h_map(uintptr_t va, const uint32_t *phys, uint32_t n) {
    uint32_t first = (uint32_t)((va - WIN_BASE) / MOY_PAGE);
    for (uint32_t i = 0; i < n; i++) {
        s_errors += s_table[first + i] != -1;
        s_errors += s_heap[phys[i]] != 1;           // only a run's page is mapped
        s_table[first + i] = (int32_t)phys[i];
    }
}

static void h_unmap(uintptr_t va, uint32_t n) {
    uint32_t first = (uint32_t)((va - WIN_BASE) / MOY_PAGE);
    for (uint32_t i = 0; i < n; i++) {
        s_errors += s_table[first + i] == -1;
        s_table[first + i] = -1;
    }
}

static void h_run_trim(void *run, size_t bytes) {
    s_errors += bytes % MOY_PAGES_LINE != 0;
    uint32_t first = (uint32_t)(((uintptr_t)run - HEAP_BASE) / MOY_PAGE);
    uint32_t k = (uint32_t)(bytes / MOY_PAGE) + 1u;
    if (first >= s_npages || s_len[first] < k) {
        s_errors++;
        return;
    }
    memset(s_heap + first + k, 0, s_len[first] - k);
    s_len[first] = (uint16_t)k;
}

// The window's lines dropped: only over mapped pages, and before the pages
// they cover go back to the heap (moy_pages_host_forgot counts the bytes).
static void h_forget(uintptr_t va, size_t bytes) {
    uint32_t first = (uint32_t)((va - WIN_BASE) / MOY_PAGE);
    uint32_t last = (uint32_t)((va + bytes - 1u - WIN_BASE) / MOY_PAGE);
    for (uint32_t i = first; i <= last; i++) {
        s_errors += s_table[i] == -1 || s_heap[s_table[i]] != 1;
    }
    s_forgot += (uint32_t)bytes;
}

static void *h_meta_alloc(size_t n) {
    return malloc(n);
}

static void h_meta_free(void *p) {
    free(p);
}

static void h_lock(void) {
    s_errors += s_locked != 0;
    s_locked = 1;
}

static void h_unlock(void) {
    s_errors += s_locked != 1;
    s_locked = 0;
}

static const moy_pages_ops_t s_ops = {
    h_run_alloc, h_run_free, h_largest, h_room, h_take, h_map, h_unmap,
    h_run_trim, h_forget, h_meta_alloc, h_meta_free, h_lock, h_unlock, h_run_held,
};

// A fresh heap of `heap_pages` and a window of `window_pages` (0: none).
int moy_pages_host_reset(uint32_t heap_pages, uint32_t window_pages) {
    moy_pages_reset();
    s_npages = heap_pages < HEAP_MAX ? heap_pages : HEAP_MAX;
    memset(s_heap, 0, sizeof(s_heap));
    memset(s_len, 0, sizeof(s_len));
    for (uint32_t i = 0; i < MOY_PAGES_MAX; i++) {
        s_table[i] = -1;
    }
    s_errors = s_taken = s_locked = s_forgot = 0;
    return window_pages ? moy_pages_init(&s_ops, WIN_BASE, window_pages) : 0;
}

void moy_pages_host_pin(uint32_t page) {
    if (page < s_npages && s_heap[page] == 0) {
        s_heap[page] = 2;
    }
}

uint32_t moy_pages_host_free_pages(void) {
    uint32_t n = 0;
    for (uint32_t i = 0; i < s_npages; i++) {
        n += s_heap[i] == 0;
    }
    return n;
}

int32_t moy_pages_host_entry(uint32_t window_page) {
    return window_page < MOY_PAGES_MAX ? s_table[window_page] : -1;
}

uint32_t moy_pages_host_errors(void) {
    return s_errors;
}

uintptr_t moy_pages_host_window(void) {
    return WIN_BASE;
}

uint32_t moy_pages_host_forgot(void) {
    return s_forgot;
}
