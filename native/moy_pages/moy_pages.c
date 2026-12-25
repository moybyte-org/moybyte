// moy_pages: the window's bookkeeping and a block's runs (moy_pages.h).

#include "moy_pages.h"

#include <string.h>

typedef struct {
    uint32_t bytes;              // whole cache lines
    uint16_t first;              // its first window page
    uint16_t pages;
    uint8_t nruns;
    uint8_t run_pages[MOY_PAGES_RUNS];
    void *runs[MOY_PAGES_RUNS];
} block_t;

static struct {
    const moy_pages_ops_t *ops;
    uintptr_t base;
    uint32_t pages;
    uint32_t used[MOY_PAGES_MAX / 32u];   // a window page's bit: mapped
    block_t *blocks[MOY_PAGES_BLOCKS];
    uint32_t nused, peak, made, refused;
} P;

uintptr_t moy_pages_lo, moy_pages_hi;

static bool used_at(uint32_t i) {
    return (P.used[i / 32u] >> (i % 32u)) & 1u;
}

static void mark(uint32_t first, uint32_t n, bool on) {
    for (uint32_t i = first; i < first + n; i++) {
        if (on) {
            P.used[i / 32u] |= 1u << (i % 32u);
        } else {
            P.used[i / 32u] &= ~(1u << (i % 32u));
        }
    }
}

// The first run of `n` free window pages; -1 where there is none.
static int32_t first_fit(uint32_t n) {
    uint32_t run = 0;
    for (uint32_t i = 0; i < P.pages; i++) {
        run = used_at(i) ? 0u : run + 1u;
        if (run == n) {
            return (int32_t)(i + 1u - n);
        }
    }
    return -1;
}

static uint32_t longest_free(void) {
    uint32_t run = 0, best = 0;
    for (uint32_t i = 0; i < P.pages; i++) {
        run = used_at(i) ? 0u : run + 1u;
        best = run > best ? run : best;
    }
    return best;
}

int moy_pages_init(const moy_pages_ops_t *ops, uintptr_t base, uint32_t pages) {
    if (ops == NULL || pages == 0 || pages > MOY_PAGES_MAX || base % MOY_PAGE != 0) {
        return -1;
    }
    memset(&P, 0, sizeof(P));
    P.ops = ops;
    P.base = base;
    P.pages = pages;
    moy_pages_lo = base;
    moy_pages_hi = base + (uintptr_t)pages * MOY_PAGE;
    return 0;
}

void moy_pages_reset(void) {
    if (P.ops != NULL) {
        for (uint32_t i = 0; i < MOY_PAGES_BLOCKS; i++) {
            if (P.blocks[i] != NULL) {
                P.ops->meta_free(P.blocks[i]);
            }
        }
    }
    memset(&P, 0, sizeof(P));
    moy_pages_lo = moy_pages_hi = 0;
}

bool moy_pages_wants(size_t n) {
    return P.pages != 0 && n >= MOY_PAGES_MIN;
}

size_t moy_pages_from(void) {
    return P.pages != 0 ? MOY_PAGES_MIN : 0u;
}

bool moy_pages_owns(const void *p) {
    uintptr_t a = (uintptr_t)p;
    return a >= moy_pages_lo && a < moy_pages_hi;
}

// The heap's runs for `bytes` (whole cache lines) added to `b`, their
// physical pages into `phys`: as few runs as the heap can give, each a whole
// number of pages but the last, which ends where the bytes do and shares its
// last page with the heap. False (and every run this call took given back)
// where the heap has too few pages or `b` would hold more than
// MOY_PAGES_RUNS pieces.
static bool gather(block_t *b, size_t bytes, uint32_t *phys) {
    const moy_pages_ops_t *o = P.ops;
    uint8_t had = b->nruns;
    size_t left = bytes;
    uint32_t got = 0;
    while (left > 0) {
        if (b->nruns == MOY_PAGES_RUNS) {
            break;
        }
        size_t ask = left;
        void *r = o->run_alloc(ask);
        if (r == NULL) {
            // A run of k pages needs a block of k + 1 pages and a few bytes
            // (the alignment in front, the tail behind), so the largest block
            // says where to start, a page less where the bytes do not fit;
            // the heap's answer is the one that counts.
            size_t big = o->largest() / MOY_PAGE;
            size_t k = big > 2u ? big - 1u : 1u;
            ask = k * MOY_PAGE < left ? k * MOY_PAGE : left;
            for (bool first = true; (r = o->run_alloc(ask)) == NULL && ask > MOY_PAGE;
                 first = false) {
                ask = first ? (ask - 1u) / MOY_PAGE * MOY_PAGE
                            : (ask / MOY_PAGE + 1u) / 2u * MOY_PAGE;
            }
            if (r == NULL) {
                break;
            }
        }
        uint32_t k = (uint32_t)((ask + MOY_PAGE - 1u) / MOY_PAGE);
        o->take(r, ask, phys + got);
        b->runs[b->nruns] = r;
        b->run_pages[b->nruns] = (uint8_t)k;
        b->nruns++;
        got += k;
        left -= ask;
    }
    if (left == 0) {
        return true;
    }
    for (uint32_t i = had; i < b->nruns; i++) {
        o->run_free(b->runs[i]);
    }
    b->nruns = had;
    return false;
}

static size_t lines(size_t n) {
    return (n + MOY_PAGES_LINE - 1u) / MOY_PAGES_LINE * MOY_PAGES_LINE;
}

static uint32_t pages_of(size_t bytes) {
    return (uint32_t)((bytes + MOY_PAGE - 1u) / MOY_PAGE);
}

void *moy_pages_alloc(size_t n) {
    if (!moy_pages_wants(n)) {
        return NULL;
    }
    const moy_pages_ops_t *o = P.ops;
    size_t bytes = lines(n);
    uint32_t need = pages_of(bytes);
    void *out = NULL;
    uint32_t *phys = o->meta_alloc(need * sizeof(uint32_t));
    if (phys == NULL) {
        return NULL;
    }
    o->lock();
    int32_t slot = -1;
    for (uint32_t i = 0; i < MOY_PAGES_BLOCKS && slot < 0; i++) {
        slot = P.blocks[i] == NULL ? (int32_t)i : -1;
    }
    int32_t first = slot < 0 ? -1 : first_fit(need);
    block_t *b = first < 0 ? NULL : o->meta_alloc(sizeof(block_t));
    if (b != NULL) {
        memset(b, 0, sizeof(*b));
        if (gather(b, bytes, phys)) {
            b->bytes = (uint32_t)bytes;
            b->first = (uint16_t)first;
            b->pages = (uint16_t)need;
            mark((uint32_t)first, need, true);
            out = (void *)(P.base + (uintptr_t)first * MOY_PAGE);
            o->map((uintptr_t)out, phys, need);
            P.blocks[slot] = b;
            P.nused += need;
            P.peak = P.nused > P.peak ? P.nused : P.peak;
            P.made++;
        } else {
            o->meta_free(b);
        }
    }
    if (out == NULL) {
        P.refused++;
    }
    o->unlock();
    o->meta_free(phys);
    return out;
}

// The record of the block that starts at `p`, under the lock; NULL for any
// other address.
static block_t *block_at(const void *p, uint32_t *slot) {
    uint32_t first = (uint32_t)(((uintptr_t)p - P.base) / MOY_PAGE);
    if ((uintptr_t)p != P.base + (uintptr_t)first * MOY_PAGE) {
        return NULL;
    }
    for (uint32_t i = 0; i < MOY_PAGES_BLOCKS; i++) {
        if (P.blocks[i] != NULL && P.blocks[i]->first == first) {
            *slot = i;
            return P.blocks[i];
        }
    }
    return NULL;
}

bool moy_pages_grow(void *p, size_t n) {
    if (!moy_pages_owns(p)) {
        return false;
    }
    const moy_pages_ops_t *o = P.ops;
    size_t bytes = lines(n);
    uint32_t need = pages_of(bytes);
    uint32_t *phys = o->meta_alloc((need > 0 ? need : 1u) * sizeof(uint32_t));
    if (phys == NULL) {
        return false;
    }
    bool ok = false;
    uint32_t slot;
    o->lock();
    block_t *b = block_at(p, &slot);
    if (b != NULL && bytes <= b->bytes) {
        ok = true;
    } else if (b != NULL && b->bytes % MOY_PAGE == 0 && b->first + need <= P.pages) {
        uint32_t end = b->first + b->pages, more = need - b->pages;
        bool room = true;
        for (uint32_t i = end; i < end + more && room; i++) {
            room = !used_at(i);
        }
        if (room && gather(b, bytes - b->bytes, phys)) {
            o->map(P.base + (uintptr_t)end * MOY_PAGE, phys, more);
            mark(end, more, true);
            b->bytes = (uint32_t)bytes;
            b->pages = (uint16_t)need;
            P.nused += more;
            P.peak = P.nused > P.peak ? P.nused : P.peak;
            ok = true;
        }
    }
    o->unlock();
    o->meta_free(phys);
    return ok;
}

bool moy_pages_cut(void *p, size_t n) {
    const moy_pages_ops_t *o = P.ops;
    if (!moy_pages_owns(p) || n == 0 || o->run_trim == NULL) {
        return false;
    }
    size_t bytes = lines(n);
    uint32_t slot;
    o->lock();
    block_t *b = block_at(p, &slot);
    bool ok = b != NULL && bytes <= b->bytes;
    if (ok && bytes < b->bytes) {
        // The run the new end falls in, and how much of it stays.
        size_t at = 0, keep = 0;
        uint32_t r = 0;
        for (; r < b->nruns; r++) {
            size_t rb = r + 1u == b->nruns ? b->bytes - at : (size_t)b->run_pages[r] * MOY_PAGE;
            if (at + rb >= bytes) {
                keep = bytes - at;
                break;
            }
            at += rb;
        }
        // The window lets go of the cut bytes before the heap has them back.
        uint32_t need = pages_of(bytes);
        uintptr_t va = P.base + (uintptr_t)b->first * MOY_PAGE;
        if ((size_t)need * MOY_PAGE > bytes) {
            o->forget(va + bytes, (size_t)need * MOY_PAGE - bytes);
        }
        if (need < b->pages) {
            o->unmap(va + (uintptr_t)need * MOY_PAGE, b->pages - need);
            mark(b->first + need, b->pages - need, false);
            P.nused -= b->pages - need;
        }
        o->run_trim(b->runs[r], keep);
        for (uint32_t k = r + 1u; k < b->nruns; k++) {
            o->run_free(b->runs[k]);
        }
        b->nruns = (uint8_t)(r + 1u);
        b->run_pages[r] = (uint8_t)pages_of(keep);
        b->pages = (uint16_t)need;
        b->bytes = (uint32_t)bytes;
    }
    o->unlock();
    return ok;
}

bool moy_pages_free(void *p) {
    if (!moy_pages_owns(p)) {
        return false;
    }
    const moy_pages_ops_t *o = P.ops;
    uint32_t first = (uint32_t)(((uintptr_t)p - P.base) / MOY_PAGE);
    o->lock();
    for (uint32_t i = 0; i < MOY_PAGES_BLOCKS; i++) {
        block_t *b = P.blocks[i];
        if (b == NULL || b->first != first) {
            continue;
        }
        o->unmap((uintptr_t)p, b->pages);
        for (uint32_t r = 0; r < b->nruns; r++) {
            o->run_free(b->runs[r]);
        }
        mark(first, b->pages, false);
        P.nused -= b->pages;
        P.blocks[i] = NULL;
        o->meta_free(b);
        break;
    }
    o->unlock();
    return true;
}

size_t moy_pages_held(const void *p) {
    if (!moy_pages_owns(p)) {
        return 0;
    }
    const moy_pages_ops_t *o = P.ops;
    uint32_t first = (uint32_t)(((uintptr_t)p - P.base) / MOY_PAGE);
    size_t held = 0;
    o->lock();
    for (uint32_t i = 0; i < MOY_PAGES_BLOCKS; i++) {
        const block_t *b = P.blocks[i];
        if (b == NULL || b->first != first) {
            continue;
        }
        // Every run is whole pages but the last, which ends where the
        // block's bytes do.
        size_t left = b->bytes;
        for (uint32_t r = 0; r < b->nruns; r++) {
            size_t whole = (size_t)b->run_pages[r] * MOY_PAGE;
            size_t bytes = r + 1u < b->nruns && whole < left ? whole : left;
            held += o->run_held(b->runs[r], bytes);
            left -= bytes;
        }
        break;
    }
    o->unlock();
    return held;
}

size_t moy_pages_room(void) {
    if (P.pages == 0) {
        return 0;
    }
    size_t heap = P.ops->room(MOY_PAGES_RUNS);
    P.ops->lock();
    size_t window = (size_t)longest_free() * MOY_PAGE;
    P.ops->unlock();
    return heap < window ? heap : window;
}

void moy_pages_stats(moy_pages_stats_t *out) {
    memset(out, 0, sizeof(*out));
    if (P.pages == 0) {
        return;
    }
    P.ops->lock();
    out->window = P.pages;
    out->used = P.nused;
    out->longest = longest_free();
    for (uint32_t i = 0; i < MOY_PAGES_BLOCKS; i++) {
        if (P.blocks[i] != NULL) {
            out->blocks++;
            out->runs += P.blocks[i]->nruns;
        }
    }
    out->peak = P.peak;
    out->made = P.made;
    out->refused = P.refused;
    P.ops->unlock();
}
