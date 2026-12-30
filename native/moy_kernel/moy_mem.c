// moy_mem: the PSRAM ledger (moy_mem.h has the rules).

#include "moy_mem.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "moy_kmem.h"
#include "moy_platform.h"
#ifdef MOY_THREADS
#include <sched.h>
#endif

#if __has_include("moy_play.h")
#include "moy_play.h"
#else
uint32_t moy_share_cap(uint8_t row);
#endif
#pragma weak moy_share_cap

// moy_share_cap's two answers that are no cap (moy_play.h), restated for a
// build without the Player.
#define CAP_ABSENT 0xFFFFFFFFu
#define CAP_NONE 0xFFFFFFFEu
#ifdef MOY_SHARE_ABSENT
_Static_assert(CAP_ABSENT == MOY_SHARE_ABSENT && CAP_NONE == MOY_SHARE_NONE,
               "moy_play.h's MOY_SHARE_ABSENT and MOY_SHARE_NONE");
#endif

// The heap and table size the ledger is made with when nobody made it first:
// the board's (moy_kmem.c), or the host's C library (moy_mem_host.c).
const moy_mem_ops_t *moy_mem_platform(uint32_t *entries);

#define ROW_BITS 25u
#define ROW_OF(nr) ((nr) >> ROW_BITS)
#define BYTES_OF(nr) ((nr) & MOY_MEM_BLOCK_MAX)

typedef struct {
    uintptr_t p;                // 0: a free slot
    uint32_t ra;
    uint32_t nr;                // bytes, and the row's index above ROW_BITS
} ent_t;

// A board without PSRAM keeps no table (moy_mem_platform), so its rows are
// the standing ones, each tagged with its kind's name, and the ledger's
// statics are its one internal heap's: a row holds the longest kind name,
// and a reason (moy_mem_why) its first WHY_LEN bytes.
#if defined(MOY_ON_BOARD) && !defined(MOY_HAS_PSRAM)
#define TAG_LEN 8u
#define WHY_LEN 128u
#else
#define TAG_LEN (MOY_MEM_TAG + 1u)
#define WHY_LEN 256u
#endif

typedef struct {
    uint8_t kind;
    uint8_t live : 1;
    uint8_t run : 1;            // it reserves (moy_mem_need) until moy_mem_need_end
    uint16_t gen;
    char tag[TAG_LEN];
    uint32_t bytes, charge, pending, blocks;
    uint32_t need, at;          // a run's reservation, and its bytes when it was made
} row_t;

// The task that asks: a board's FreeRTOS task, and off a board one for every
// caller (the host and the desktop VM run their VM's work on one).
#ifdef MOY_ON_BOARD
typedef TaskHandle_t who_t;
static who_t me(void) {
    return xTaskGetCurrentTaskHandle();
}
#else
typedef void *who_t;
static who_t me(void) {
    return (void *)1;
}
#endif

// A cache (moy_mem.h, THE CACHES): its block, its order and age, its holds,
// whether it is pages, and its owner's drop.
typedef struct {
    uintptr_t p;                // 0: a free slot
    uint32_t n, seq;
    uint8_t order, holds, paged;
    void (*drop)(void *ctx);
    void *ctx;
} cache_t;

static const char *const ORDER_NAMES[MOY_MEM_ORDERS] = {
    "pool", "stamp", "snapshot", "retained", "held page", "backdrop", "strip", "bake",
    "cover", "letters",
};

static const char *const KIND_NAMES[MOY_MEM_KINDS] = {
    "procs", "media", "rings", "elf", "lanes", "heap", "glass", "bufs", "kernel", "cache",
    "ui",
};

// The rows live beside the block table, off internal SRAM where the board
// has PSRAM; a board with no table (moy_kmem.h: no PSRAM), where nothing is
// booked to a row, keeps the standing rows alone and gives its one heap no
// block for them, as does one whose block cannot be had.
#define STANDING (1u + MOY_MEM_KINDS)

static struct {
    const moy_mem_ops_t *ops;
    ent_t *tab;
    uint32_t cap, used;
    row_t *rows;
    uint32_t nrows;
    moy_mem_stats_t st;
    size_t keep, lent;          // THE HEAP's reserve: at the desk, while a run reserves
    size_t step;                // the heap's growth step, which a cache leaves above it
    int runs;                   // rows that reserve (THE RUNS)
    bool (*post)(void (*fn)(void *arg), void *arg);   // the shortfall's way to the VM's task
    cache_t *caches;            // MOY_MEM_CACHES of them, or none
    uint32_t seq, epoch;
    size_t none_n, none_over;           // the last cache refused: its size, the least PSRAM over the reserve since
    int chaos;
    who_t vm;                   // the task that drops, or none yet
    bool elsewhere;             // the host's tests: the caller is not the VM's task
    char why[WHY_LEN];
} M;

static row_t s_standing[STANDING];

// The reason a refusal leaves (moy_mem_why), cut at WHY_LEN.
__attribute__((format(printf, 1, 2)))
static void say(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(M.why, sizeof M.why, fmt, ap);
    va_end(ap);
}

static moy_mutex_t s_lock = MOY_MUTEX_INIT;
static int s_state;             // 0 unmade, 1 being made, 2 made
static bool s_locked;           // the host's tests read it (moy_mem_host_locked)

static void lock(void) {
    moy_mutex_lock(&s_lock);
    s_locked = true;
}

static void unlock(void) {
    s_locked = false;
    moy_mutex_unlock(&s_lock);
}

static void make(const moy_mem_ops_t *ops, uint32_t entries) {
    // The mutex is made before the table is published: its control block is
    // a moy_kalloc block, which books nothing while the ledger is being made.
    lock();
    unlock();
    M.ops = ops;
    M.rows = entries > 0u
        ? ops->alloc(MOY_MEM_ROWS * sizeof(row_t), 0u, MOY_KMEM_PSRAM | MOY_KMEM_ZERO) : NULL;
    if (M.rows != NULL) {
        memset(M.rows, 0, MOY_MEM_ROWS * sizeof(row_t));
        M.nrows = MOY_MEM_ROWS;
    } else {
        memset(s_standing, 0, sizeof s_standing);
        M.rows = s_standing;
        M.nrows = STANDING;
    }
    if (entries > 0u) {
        M.tab = ops->alloc(entries * sizeof(ent_t), 0u, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
        if (M.tab != NULL) {
            memset(M.tab, 0, entries * sizeof(ent_t));
            M.cap = entries;
            M.caches = ops->alloc(MOY_MEM_CACHES * sizeof(cache_t), 0u,
                                  MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
            if (M.caches != NULL) {
                memset(M.caches, 0, MOY_MEM_CACHES * sizeof(cache_t));
            }
        }
    }
    for (uint8_t k = 0; k < MOY_MEM_KINDS; k++) {
        row_t *r = &M.rows[1u + k];
        r->kind = k;
        r->live = 1u;
        r->gen = 1u;
        snprintf(r->tag, sizeof r->tag, "%s", KIND_NAMES[k]);
    }
    M.st.rows = M.st.rows_high = MOY_MEM_KINDS;
#ifndef MOY_ON_BOARD
    M.vm = me();                // off a board every caller is the VM's task
#endif
}

static bool ensure_with(const moy_mem_ops_t *ops, uint32_t entries) {
    int st = __atomic_load_n(&s_state, __ATOMIC_ACQUIRE);
    if (st == 2) {
        return true;
    }
    int zero = 0;
    if (__atomic_compare_exchange_n(&s_state, &zero, 1, false, __ATOMIC_ACQ_REL,
                                    __ATOMIC_ACQUIRE)) {
        if (ops == NULL) {
            ops = moy_mem_platform(&entries);
        }
        make(ops, entries);
        __atomic_store_n(&s_state, 2, __ATOMIC_RELEASE);
        return true;
    }
    return false;               // being made
}

// The ledger made, waiting while another task makes it. The task making it
// never comes here: what it allocates meanwhile is booked by no one
// (moy_mem_book does not wait).
static void ensure(void) {
    while (!ensure_with(NULL, 0u)) {
#if defined(MOY_ON_BOARD)
        vTaskDelay(1);
#elif defined(MOY_THREADS)
        sched_yield();
#endif
    }
}

static bool made(void) {
    return __atomic_load_n(&s_state, __ATOMIC_ACQUIRE) == 2;
}

int moy_mem_init(const moy_mem_ops_t *ops, uint32_t entries) {
    return ensure_with(ops, entries) ? MOY_MEM_OK : MOY_MEM_BAD;
}

// -- rows ----------------------------------------------------------------------

static uint32_t handle_of(uint32_t idx) {
    return ((uint32_t)M.rows[idx].gen << 8) | idx;
}

static row_t *row_at(uint32_t h, uint32_t *idx) {
    uint32_t i = h & 0xFFu;
    if (i == 0u || i >= M.nrows || !M.rows[i].live || M.rows[i].gen != (h >> 8)) {
        return NULL;
    }
    if (idx != NULL) {
        *idx = i;
    }
    return &M.rows[i];
}

static uint32_t kind_held(uint8_t kind) {
    uint32_t sum = 0;
    for (uint32_t i = 1; i < M.nrows; i++) {
        const row_t *r = &M.rows[i];
        if (r->live && r->kind == kind) {
            sum += r->bytes + r->charge + r->pending;
        }
    }
    return sum;
}

static const char *kname(uint8_t kind) {
    return kind < MOY_MEM_KINDS ? KIND_NAMES[kind] : "?";
}

// Under the lock: whether `n` more bytes of `r` keep its kind within its cap.
static int fits(const row_t *r, uint32_t n) {
    if (r->kind > MOY_MEM_LANES || moy_share_cap == NULL) {
        return MOY_MEM_OK;
    }
    uint32_t cap = moy_share_cap(r->kind);
    if (cap == CAP_NONE) {
        return MOY_MEM_OK;
    }
    uint32_t held = kind_held(r->kind);
    bool past = cap == CAP_ABSENT || n > cap - (held < cap ? held : cap);
    if (!past) {
        return MOY_MEM_OK;
    }
    if (r->kind == MOY_MEM_PROCS) {
        M.st.over++;
        return MOY_MEM_OK;
    }
    M.st.refused++;
    if (cap == CAP_ABSENT) {
        say("moy_mem: '%s' refused %u bytes: this board's line has "
            "no %s row (native/moy_play/moy_play.h, THE SHARES' ROWS)", r->tag,
            (unsigned)n, kname(r->kind));
    } else {
        say("moy_mem: '%s' refused %u bytes: the %s cap is %u and "
            "its rows hold %u; give one of them back or raise the board's line "
            "(native/moy_play/moy_play.h, THE SHARES' ROWS)", r->tag, (unsigned)n,
            kname(r->kind), (unsigned)cap, (unsigned)held);
    }
    return MOY_MEM_FIT;
}

uint32_t moy_mem_row(uint8_t kind, const char *tag) {
    if (kind >= MOY_MEM_KINDS || tag == NULL) {
        say("moy_mem: no kind %u: a row's kind is one of "
            "moy_mem.h's MOY_MEM_*", (unsigned)kind);
        return 0u;
    }
    ensure();
    lock();
    uint32_t i = STANDING;
    while (i < M.nrows && M.rows[i].live) {
        i++;
    }
    if (i == M.nrows) {
        M.st.refused++;
        say("moy_mem: no row for '%s': all %u rows are live; end "
            "a row its owner left (moy_mem_end)", tag, (unsigned)M.nrows);
        unlock();
        return 0u;
    }
    row_t *r = &M.rows[i];
    uint16_t gen = (uint16_t)(r->gen + 1u);
    memset(r, 0, sizeof *r);
    r->gen = gen != 0u ? gen : 1u;
    r->kind = kind;
    r->live = 1u;
    snprintf(r->tag, sizeof r->tag, "%s", tag);
    if (++M.st.rows > M.st.rows_high) {
        M.st.rows_high = M.st.rows;
    }
    uint32_t h = handle_of(i);
    unlock();
    return h;
}

uint32_t moy_mem_kind_row(uint8_t kind) {
    if (kind >= MOY_MEM_KINDS) {
        return 0u;
    }
    ensure();
    return handle_of(1u + kind);
}

int moy_mem_end(uint32_t row) {
    lock();
    uint32_t i;
    row_t *r = row_at(row, &i);
    int rc = MOY_MEM_OK;
    if (r == NULL || i <= MOY_MEM_KINDS) {
        rc = MOY_MEM_STALE;
    } else if (r->bytes || r->charge || r->pending) {
        say("moy_mem: '%s' ended holding %u bytes in %u blocks and "
            "%u charged: give its blocks and uncharge it first", r->tag,
            (unsigned)r->bytes, (unsigned)r->blocks, (unsigned)r->charge);
        rc = MOY_MEM_HELD;
    } else {
        if (r->run) {
            r->run = 0u;
            __atomic_sub_fetch(&M.runs, 1, __ATOMIC_RELAXED);
        }
        r->live = 0u;
        M.st.rows--;
    }
    unlock();
    return rc;
}

int moy_mem_charge(uint32_t row, size_t n) {
    ensure();
    lock();
    row_t *r = row_at(row, NULL);
    int rc = r == NULL ? MOY_MEM_STALE : fits(r, (uint32_t)n);
    if (rc == MOY_MEM_OK) {
        r->charge += (uint32_t)n;
    }
    unlock();
    return rc;
}

void moy_mem_uncharge(uint32_t row, size_t n) {
    lock();
    row_t *r = row_at(row, NULL);
    if (r != NULL) {
        r->charge -= (uint32_t)n < r->charge ? (uint32_t)n : r->charge;
    }
    unlock();
}

// -- the block table -------------------------------------------------------------

static uint32_t slot_of(uintptr_t p) {
    uint64_t h = (uint64_t)(p >> 2) * 0x9E3779B97F4A7C15ull;
    return (uint32_t)((h >> 32) % M.cap);
}

static uint32_t find(uintptr_t p) {
    if (M.cap == 0u) {
        return UINT32_MAX;
    }
    for (uint32_t s = slot_of(p), k = 0; k < M.cap; k++, s = s + 1u == M.cap ? 0u : s + 1u) {
        if (M.tab[s].p == p) {
            return s;
        }
        if (M.tab[s].p == 0u) {
            break;
        }
    }
    return UINT32_MAX;
}

// The entry at `s` gone, the run after it shifted back so no probe breaks.
static void remove_at(uint32_t s) {
    uint32_t hole = s;
    for (uint32_t j = s + 1u == M.cap ? 0u : s + 1u; M.tab[j].p != 0u;
         j = j + 1u == M.cap ? 0u : j + 1u) {
        uint32_t home = slot_of(M.tab[j].p);
        bool moves = hole <= j ? (home <= hole || home > j) : (home <= hole && home > j);
        if (moves) {
            M.tab[hole] = M.tab[j];
            hole = j;
        }
    }
    M.tab[hole].p = 0u;
    M.used--;
}

static void off_row(const ent_t *e) {
    uint32_t i = ROW_OF(e->nr);
    if (i != 0u) {
        row_t *r = &M.rows[i];
        uint32_t n = BYTES_OF(e->nr);
        r->bytes -= n < r->bytes ? n : r->bytes;
        r->blocks -= r->blocks ? 1u : 0u;
    }
}

// Under the lock: `p` booked to row index `i`. FULL where the table is.
static int put(uintptr_t p, uint32_t n, uint32_t i, uint32_t ra) {
    if (M.cap == 0u) {
        return MOY_MEM_FULL;
    }
    uint32_t s = find(p);
    if (s != UINT32_MAX) {
        M.st.stale++;               // freed past the ledger, its address made again
        off_row(&M.tab[s]);
        remove_at(s);
    }
    if (M.used + 1u >= M.cap) {
        say("moy_mem: the block table is full (%u entries): it is "
            "sized at boot for PSRAM over MOY_MEM_ROW_MIN plus MOY_MEM_TABLE_EXTRA",
            (unsigned)M.cap);
        return MOY_MEM_FULL;
    }
    s = slot_of(p);
    while (M.tab[s].p != 0u) {
        s = s + 1u == M.cap ? 0u : s + 1u;
    }
    M.tab[s] = (ent_t){ p, ra, (n & MOY_MEM_BLOCK_MAX) | (i << ROW_BITS) };
    if (++M.used > M.st.table_high) {
        M.st.table_high = M.used;
    }
    if (i != 0u) {
        M.rows[i].bytes += n;
        M.rows[i].blocks++;
    }
    return MOY_MEM_OK;
}

static bool on_vm(void);
static bool drop_one(size_t need, size_t keep, bool pages);
static void drop_all(void);
static uint32_t cache_slot(uintptr_t p);
static size_t psram_free(void);
static size_t reserve(void);

// A take under `ra`. `quiet`: a heap that gives nothing is neither counted
// nor named nor answered with a drop, for a caller that asks again smaller
// (moy_mem_heap_grow) or frees room of its own first (moy_mem_try).
static void *take(uint32_t row, size_t n, size_t align, unsigned kmem_flags, uint32_t ra,
                  bool quiet) {
    ensure();
    if (n == 0u || n > MOY_MEM_BLOCK_MAX) {
        say("moy_mem: a take of %u bytes: a block holds 1 to %u",
            (unsigned)n, (unsigned)MOY_MEM_BLOCK_MAX);
        return NULL;
    }
    lock();
    uint32_t i;
    row_t *r = row_at(row, &i);
    if (r == NULL) {
        M.st.refused++;
        say("moy_mem: a take of %u bytes from row %u, which is no "
            "live row: make it with moy_mem_row", (unsigned)n, (unsigned)row);
        unlock();
        return NULL;
    }
    if (fits(r, (uint32_t)n) != MOY_MEM_OK) {
        unlock();
        return NULL;
    }
    r->pending += (uint32_t)n;
    bool drops = !quiet && r->kind != MOY_MEM_CACHE && on_vm();
    unlock();
    if (drops && M.chaos == MOY_MEM_CHAOS_DROP) {
        drop_all();
    }
    void *p = M.ops->alloc(n, align, kmem_flags);
    while (p == NULL && drops && drop_one(n, 0u, (kmem_flags & MOY_KMEM_PAGES) != 0u)) {
        p = M.ops->alloc(n, align, kmem_flags);
    }
    lock();
    r->pending -= (uint32_t)n;
    if (p == NULL && !quiet) {
        M.st.refused++;
        say("moy_mem: '%s' asked %u bytes and the heap gave none "
            "(free %u, largest %u): give back what the row's owner holds", r->tag,
            (unsigned)n, (unsigned)(M.ops->free_total ? M.ops->free_total() : 0u),
            (unsigned)(M.ops->largest ? M.ops->largest() : 0u));
    } else if (p != NULL && M.cap != 0u && put((uintptr_t)p, (uint32_t)n, i, ra) != MOY_MEM_OK) {
        M.st.refused++;
        unlock();
        M.ops->free(p);
        return NULL;
    }
    unlock();
    return p;
}

void *moy_mem_take(uint32_t row, size_t n, size_t align, unsigned kmem_flags) {
    return take(row, n, align, kmem_flags, (uint32_t)(uintptr_t)__builtin_return_address(0),
                false);
}

void *moy_mem_try(uint32_t row, size_t n, size_t align, unsigned kmem_flags) {
    return take(row, n, align, kmem_flags, (uint32_t)(uintptr_t)__builtin_return_address(0),
                true);
}

void *moy_mem_resize(void *p, size_t n) {
    if (p == NULL || n == 0u || n > MOY_MEM_BLOCK_MAX) {
        say("moy_mem: a resize of %p to %u bytes: a block holds 1 "
            "to %u", p, (unsigned)n, (unsigned)MOY_MEM_BLOCK_MAX);
        return NULL;
    }
    if (!made() || M.ops->resize == NULL) {
        say("moy_mem: this heap resizes no block where it stands: "
            "take a new block and give the old one");
        return NULL;
    }
    if (M.cap == 0u) {
        return M.ops->resize(p, n);
    }
    lock();
    uint32_t s = find((uintptr_t)p);
    if (s == UINT32_MAX) {
        M.st.strays++;
        say("moy_mem: a resize of %p, which the ledger never "
            "booked: resize a block the ledger took", p);
        unlock();
        return NULL;
    }
    uint32_t i = ROW_OF(M.tab[s].nr), was = BYTES_OF(M.tab[s].nr);
    if (n > was && i != 0u && fits(&M.rows[i], (uint32_t)n - was) != MOY_MEM_OK) {
        unlock();
        return NULL;
    }
    unlock();
    void *q = M.ops->resize(p, n);
    lock();
    s = find((uintptr_t)p);
    if (q == NULL) {
        say("moy_mem: a block of %u bytes at %p cannot hold %u "
            "where it stands: take a new block and give the old one", (unsigned)was, p,
            (unsigned)n);
    } else if (s != UINT32_MAX) {
        ent_t *e = &M.tab[s];
        e->nr = (uint32_t)n | (ROW_OF(e->nr) << ROW_BITS);
        if (i != 0u) {
            row_t *r = &M.rows[i];
            r->bytes = r->bytes - (was < r->bytes ? was : r->bytes) + (uint32_t)n;
        }
    }
    unlock();
    return q;
}

int moy_mem_give(void *p) {
    if (p == NULL) {
        return MOY_MEM_OK;
    }
    if (!made()) {
        return MOY_MEM_STALE;
    }
    if (M.cap == 0u) {
        M.ops->free(p);             // no table: the counters were never kept
        return MOY_MEM_OK;
    }
    lock();
    uint32_t s = find((uintptr_t)p);
    if (s == UINT32_MAX) {
        M.st.strays++;
        say("moy_mem: a give of %p, which the ledger never booked: "
            "give a block where it was taken (moy_kfree for moy_kalloc's)", p);
        unlock();
        return MOY_MEM_STALE;
    }
    if (ROW_OF(M.tab[s].nr) == 1u + MOY_MEM_CACHE) {
        uint32_t c = cache_slot((uintptr_t)p);
        if (c != UINT32_MAX) {
            M.caches[c].p = 0u;
        }
    }
    off_row(&M.tab[s]);
    remove_at(s);
    unlock();
    M.ops->free(p);
    return MOY_MEM_OK;
}

int moy_mem_book(uint32_t row, void *p, size_t n, uint32_t ra) {
    if (p == NULL || n > MOY_MEM_BLOCK_MAX) {
        return MOY_MEM_BAD;
    }
    if (!made() && !ensure_with(NULL, 0u)) {
        return MOY_MEM_STALE;
    }
    if (M.cap == 0u) {
        return MOY_MEM_OK;
    }
    lock();
    uint32_t i = 0u;
    row_t *r = row == 0u ? NULL : row_at(row, &i);
    int rc = MOY_MEM_STALE;
    if (row == 0u || r != NULL) {
        if (r != NULL && r->kind == MOY_MEM_PROCS) {
            (void)fits(r, (uint32_t)n);     // counted, never refused
        }
        rc = put((uintptr_t)p, (uint32_t)n, i, ra);
    }
    unlock();
    return rc;
}

uint32_t moy_mem_unbook(void *p) {
    if (p == NULL || !made() || M.cap == 0u) {
        return 0u;
    }
    lock();
    uint32_t s = find((uintptr_t)p), h = 0u;
    if (s != UINT32_MAX) {
        uint32_t i = ROW_OF(M.tab[s].nr);
        h = i != 0u ? handle_of(i) : 0u;
        uint32_t c = i == 1u + MOY_MEM_CACHE ? cache_slot((uintptr_t)p) : UINT32_MAX;
        if (c != UINT32_MAX) {
            M.caches[c].p = 0u;
        }
        off_row(&M.tab[s]);
        remove_at(s);
    }
    unlock();
    return h;
}

int moy_mem_move(void *p, uint32_t row) {
    if (p == NULL || !made() || M.cap == 0u) {
        return MOY_MEM_STALE;
    }
    lock();
    uint32_t i;
    uint32_t s = find((uintptr_t)p);
    row_t *r = row_at(row, &i);
    int rc = MOY_MEM_STALE;
    if (s != UINT32_MAX && r != NULL) {
        ent_t *e = &M.tab[s];
        off_row(e);
        uint32_t n = BYTES_OF(e->nr);
        e->nr = n | (i << ROW_BITS);
        r->bytes += n;
        r->blocks++;
        rc = MOY_MEM_OK;
    }
    unlock();
    return rc;
}

uint32_t moy_mem_ra_of(const void *p) {
    if (p == NULL || !made() || M.cap == 0u) {
        return 0u;
    }
    lock();
    uint32_t s = find((uintptr_t)p);
    uint32_t ra = s == UINT32_MAX ? 0u : M.tab[s].ra;
    unlock();
    return ra;
}

uint32_t moy_mem_bytes_of(const void *p) {
    if (p == NULL || !made() || M.cap == 0u) {
        return 0u;
    }
    lock();
    uint32_t s = find((uintptr_t)p);
    uint32_t n = s == UINT32_MAX ? 0u : BYTES_OF(M.tab[s].nr);
    unlock();
    return n;
}

uint32_t moy_mem_row_of(const void *p) {
    if (p == NULL || !made() || M.cap == 0u) {
        return 0u;
    }
    lock();
    uint32_t s = find((uintptr_t)p), h = 0u;
    if (s != UINT32_MAX && ROW_OF(M.tab[s].nr) != 0u) {
        h = handle_of(ROW_OF(M.tab[s].nr));
    }
    unlock();
    return h;
}

uint32_t moy_mem_give_row(uint32_t row) {
    if (!made() || M.cap == 0u) {
        return 0u;
    }
    uint32_t n = 0u;
    for (;;) {
        // A batch taken off the table under the lock, freed outside it.
        void *batch[16];
        uint32_t k = 0u;
        lock();
        uint32_t i;
        if (row_at(row, &i) != NULL) {
            for (uint32_t s = 0u; s < M.cap && k < 16u;) {
                if (M.tab[s].p != 0u && ROW_OF(M.tab[s].nr) == i) {
                    batch[k++] = (void *)M.tab[s].p;
                    off_row(&M.tab[s]);
                    remove_at(s);       // the run after it shifts back into `s`
                } else {
                    s++;
                }
            }
        }
        unlock();
        for (uint32_t j = 0u; j < k; j++) {
            M.ops->free(batch[j]);
        }
        n += k;
        if (k < 16u) {
            return n;
        }
    }
}

// -- the caches ----------------------------------------------------------------

static bool on_vm(void) {
    return M.vm != (who_t)0 && !M.elsewhere && me() == M.vm;
}

void moy_mem_vm(void) {
    ensure();
    M.vm = me();
}

static const char *oname(uint8_t order) {
    return order < MOY_MEM_ORDERS ? ORDER_NAMES[order] : "?";
}

// Under the lock: the cache slot of block `p`, or UINT32_MAX.
static uint32_t cache_slot(uintptr_t p) {
    if (M.caches == NULL) {
        return UINT32_MAX;
    }
    for (uint32_t c = 0u; c < MOY_MEM_CACHES; c++) {
        if (M.caches[c].p == p) {
            return c;
        }
    }
    return UINT32_MAX;
}

// Under the lock: a cache slot for block `p` of `n` bytes, or UINT32_MAX.
static uint32_t cache_put(uintptr_t p, uint32_t n, uint8_t order, void (*drop)(void *ctx),
                          void *ctx) {
    uint32_t c = cache_slot(0u);
    if (c == UINT32_MAX) {
        return c;
    }
    bool paged = M.ops->paged != NULL && M.ops->paged((const void *)p);
    M.caches[c] = (cache_t){ p, n, ++M.seq, order, 0u, paged ? 1u : 0u, drop, ctx };
    return c;
}

// Under the lock: the unheld cache to drop next -- the lowest order, the
// oldest in it -- or UINT32_MAX.
static uint32_t victim(void) {
    uint32_t best = UINT32_MAX;
    for (uint32_t c = 0u; M.caches != NULL && c < MOY_MEM_CACHES; c++) {
        const cache_t *k = &M.caches[c];
        if (k->p == 0u || k->holds != 0u) {
            continue;
        }
        if (best == UINT32_MAX || k->order < M.caches[best].order
            || (k->order == M.caches[best].order && k->seq < M.caches[best].seq)) {
            best = c;
        }
    }
    return best;
}

// Cache `c` off both tables under the lock, then dropped and freed after it.
static void drop_at(uint32_t c) {
    cache_t k = M.caches[c];
    M.caches[c].p = 0u;
    uint32_t s = find(k.p);
    if (s != UINT32_MAX) {
        off_row(&M.tab[s]);
        remove_at(s);
    }
    M.st.drops++;
    M.st.drop_bytes += k.n;
    __atomic_add_fetch(&M.epoch, 1u, __ATOMIC_RELEASE);
    unlock();
    if (k.drop != NULL) {
        k.drop(k.ctx);
    }
    M.ops->free((void *)k.p);
    lock();
}

// The longest piece a cache's drop is sure to leave free: all of it, or for
// one that is pages the longest of its runs, which are whole 64 KB pages, 16
// at most (native/moy_pages/moy_pages.h, MOY_PAGE and MOY_PAGES_RUNS).
static size_t piece(const cache_t *k) {
    size_t whole = k->n / (64u * 1024u);
    return !k->paged ? k->n : (whole + 15u) / 16u * (64u * 1024u);
}

// One cache dropped toward `need` bytes with `keep` left free beside them
// (the reserve, for a growth): false where none can help -- the unheld ones
// hold less than the shortfall, or only contiguity is short and each left is
// pages in pieces too small for a take that is no pages.
static bool drop_one(size_t need, size_t keep, bool pages) {
    size_t free = psram_free();
    lock();
    uint32_t c = victim();
    if (c != UINT32_MAX && free != SIZE_MAX) {
        size_t unheld = 0u;
        bool flat = false;          // one's drop leaves a block a take can use
        for (uint32_t i = 0u; i < MOY_MEM_CACHES; i++) {
            const cache_t *k = &M.caches[i];
            if (k->p != 0u && k->holds == 0u) {
                unheld += k->n;
                flat = flat || !k->paged || piece(k) >= need;
            }
        }
        size_t want = need + keep;
        if (free < want ? free + unheld < want : (!pages && !flat)) {
            c = UINT32_MAX;
        }
    }
    if (c != UINT32_MAX) {
        drop_at(c);
    }
    unlock();
    return c != UINT32_MAX;
}

static void drop_all(void) {
    lock();
    for (uint32_t c = victim(); c != UINT32_MAX; c = victim()) {
        drop_at(c);
    }
    unlock();
}

// Why a cache of `n` bytes is not to be made now, or NULL. `free` gets
// PSRAM's free bytes.
static const char *cache_no(size_t n, size_t *free) {
    size_t line = reserve() + M.step, big = SIZE_MAX;
    size_t f = *free = psram_free();
    if (f != SIZE_MAX && f >= n && f - n < line + 2u * M.step) {
        big = M.ops->largest != NULL ? M.ops->largest() : SIZE_MAX;
    }
    return M.caches == NULL ? "this board keeps no caches"
        : M.chaos == MOY_MEM_CHAOS_REFUSE ? "the chaos lever refuses every cache"
        : f != SIZE_MAX && (f < n || f - n < line) ? "PSRAM's free bytes"
        : big != SIZE_MAX && (big >= n ? big - n : big) < M.step ? "PSRAM's largest block"
        : NULL;
}

bool moy_mem_whole(void) {
    ensure();
    return M.ops->largest == NULL || M.ops->largest() >= M.step;
}

// Whether a cache of `n` bytes is refused as one that size or smaller was: no more
// has come free since the least there was than it or a page needs.
#define NONE_STEP 65536u
static size_t over_reserve(size_t free) {
    size_t keep = reserve();
    return free > keep ? free - keep : 0u;
}

static bool refused_yet(size_t n) {
    if (M.none_n == 0u || n < M.none_n) {
        return false;
    }
    const size_t over = over_reserve(psram_free());
    lock();
    M.none_over = over < M.none_over ? over : M.none_over;
    const bool yet = over - M.none_over < (n < NONE_STEP ? n : NONE_STEP);
    unlock();
    return yet;
}

void *moy_mem_cache(uint8_t order, size_t n, unsigned kmem_flags,
                    void (*drop)(void *ctx), void *ctx) {
    uint32_t ra = (uint32_t)(uintptr_t)__builtin_return_address(0);
    ensure();
    if (order >= MOY_MEM_ORDERS || n == 0u || n > MOY_MEM_BLOCK_MAX) {
        say("moy_mem: a cache of %u bytes of order %u: its order is "
            "one of moy_mem.h's and a block holds 1 to %u", (unsigned)n, (unsigned)order,
            (unsigned)MOY_MEM_BLOCK_MAX);
        return NULL;
    }
    if (refused_yet(n)) {
        return NULL;
    }
    size_t free;
    const char *no = cache_no(n, &free);
    void *p = NULL;
    if (no == NULL) {
        p = take(moy_mem_kind_row(MOY_MEM_CACHE), n, 64u, kmem_flags, ra, true);
        no = p == NULL ? "the heap gave none" : NULL;
    }
    const size_t over = no != NULL ? over_reserve(psram_free()) : 0u;
    lock();
    if (no != NULL) {
        M.none_n = n;
        M.none_over = over;
    } else if (n >= M.none_n) {
        M.none_n = 0u;
    }
    if (p != NULL && cache_put((uintptr_t)p, (uint32_t)n, order, drop, ctx) == UINT32_MAX) {
        no = "every cache slot is taken";
    }
    if (no != NULL) {
        M.st.cache_refused++;
        say("moy_mem: a %s cache of %u bytes refused (%s): free %u, "
            "the reserve %u and a growth step %u stay the heap's; its holder draws "
            "without it", oname(order), (unsigned)n, no,
            (unsigned)(free == SIZE_MAX ? 0u : free), (unsigned)reserve(),
            (unsigned)M.step);
    }
    unlock();
    if (no != NULL && p != NULL) {
        (void)moy_mem_give(p);
        p = NULL;
    }
    return p;
}

int moy_mem_cache_of(void *p, uint8_t order, void (*drop)(void *ctx), void *ctx) {
    if (p == NULL || order >= MOY_MEM_ORDERS) {
        return MOY_MEM_BAD;
    }
    if (!made() || M.cap == 0u) {
        return MOY_MEM_STALE;
    }
    lock();
    uint32_t s = find((uintptr_t)p);
    int rc = MOY_MEM_STALE;
    if (s != UINT32_MAX) {
        uint32_t c = cache_slot((uintptr_t)p);
        ent_t *e = &M.tab[s];
        if (c == UINT32_MAX) {
            c = cache_put((uintptr_t)p, BYTES_OF(e->nr), order, drop, ctx);
        } else {
            M.caches[c] = (cache_t){ (uintptr_t)p, BYTES_OF(e->nr), ++M.seq, order, 0u,
                                     M.caches[c].paged, drop, ctx };
        }
        if (c == UINT32_MAX) {
            say("moy_mem: no cache slot for a %s of %u bytes: all %u "
                "are live", oname(order), (unsigned)BYTES_OF(e->nr),
                (unsigned)MOY_MEM_CACHES);
            rc = MOY_MEM_FULL;
        } else {
            uint32_t n = BYTES_OF(e->nr);
            off_row(e);
            e->nr = n | ((1u + MOY_MEM_CACHE) << ROW_BITS);
            M.rows[1u + MOY_MEM_CACHE].bytes += n;
            M.rows[1u + MOY_MEM_CACHE].blocks++;
            rc = MOY_MEM_OK;
        }
    }
    unlock();
    return rc;
}

int moy_mem_uncache(void *p, uint32_t row) {
    if (p == NULL || !made() || M.cap == 0u) {
        return MOY_MEM_STALE;
    }
    lock();
    uint32_t c = cache_slot((uintptr_t)p), i;
    int rc = MOY_MEM_STALE;
    if (c != UINT32_MAX && row_at(row, &i) != NULL) {
        M.caches[c].p = 0u;
        rc = MOY_MEM_OK;
    }
    unlock();
    return rc == MOY_MEM_OK ? moy_mem_move(p, row) : rc;
}

static void hold_by(void *cache, int d) {
    if (cache == NULL || !made()) {
        return;
    }
    lock();
    uint32_t c = cache_slot((uintptr_t)cache);
    if (c != UINT32_MAX) {
        cache_t *k = &M.caches[c];
        k->holds = (uint8_t)(d > 0 ? (k->holds < 255u ? k->holds + 1u : 255u)
                                   : (k->holds ? k->holds - 1u : 0u));
    }
    unlock();
}

void moy_mem_hold(void *cache) {
    hold_by(cache, 1);
}

void moy_mem_unhold(void *cache) {
    hold_by(cache, -1);
}

bool moy_mem_cached(const void *p) {
    if (p == NULL || !made()) {
        return false;
    }
    lock();
    bool yes = cache_slot((uintptr_t)p) != UINT32_MAX;
    unlock();
    return yes;
}

static size_t reserved(uint32_t but);
static size_t psram_largest(void);

// The bytes a block of pages could be made of now: whole pages, which the
// free bytes hold fewer of than their sum where the heap is in pieces.
static size_t page_room(void) {
    return M.ops->page_room != NULL ? M.ops->page_room() : psram_free();
}

// Whether PSRAM has `total` bytes free beside what the runs but row index
// `but` have still to take, and a block of `block` (with `pages`, `total`
// as one block of pages: that many bytes in whole pages); on the VM's task,
// after the unheld caches it took to get there were dropped in the drop
// order.
static bool room_here(size_t total, size_t block, uint32_t but, bool pages) {
    for (;;) {
        size_t free = psram_free(), keep = reserved(but), big = psram_largest();
        size_t have = free == SIZE_MAX ? SIZE_MAX : free > keep ? free - keep : 0u;
        if (pages) {
            size_t whole = page_room();
            have = whole < have ? whole : have;
        }
        if (have >= total && big >= block) {
            return true;
        }
        bool total_short = have < total;
        if (!on_vm() || !drop_one(total_short ? total : block, total_short ? keep : 0u, pages)) {
            return false;
        }
    }
}

typedef struct {
    size_t total, block;
    uint32_t but;
    bool pages, ok;
} post_t;

static void post_served(void *arg) {
    post_t *q = arg;
    q->ok = room_here(q->total, q->block, q->but, q->pages);
}

// room_here from any task: on another one, posted to the VM's task through
// the kernel's poster, the caller waiting for it (THE SHORTFALL). `who`
// names the asker in the refusal.
static bool room_for(size_t total, size_t block, uint32_t but, bool pages, const char *who) {
    if (room_here(total, block, but, pages)) {
        return true;
    }
    bool (*post)(void (*fn)(void *arg), void *arg) = M.post;
    bool posted = false;
    post_t q = { total, block, but, pages, false };
    if (!on_vm() && post != NULL && post(post_served, &q)) {
        posted = true;
        lock();
        M.st.posts++;
        unlock();
        if (q.ok) {
            return true;
        }
    }
    size_t free = psram_free(), big = psram_largest(), whole = pages ? page_room() : 0u;
    lock();
    say("moy_mem: %s needs %u bytes %s %u: PSRAM has "
        "%u free, %u of it reserved for runs, its largest block %u, and %s; close what "
        "holds PSRAM", who, (unsigned)total, pages ? "as pages, which whole pages hold"
        : "and a block of", (unsigned)(pages ? whole : block),
        (unsigned)(free == SIZE_MAX ? 0u : free), (unsigned)reserved(but),
        (unsigned)(big == SIZE_MAX ? 0u : big),
        on_vm() || posted ? "the caches left cannot make the rest"
        : "no VM's task took the shortfall");
    unlock();
    return false;
}

bool moy_mem_room(size_t total, size_t block) {
    ensure();
    return room_here(total, block, 0u, false);
}

bool moy_mem_drop(size_t total, bool pages) {
    ensure();
    return on_vm() && drop_one(total, 0u, pages);
}

bool moy_mem_post(size_t total, size_t block) {
    ensure();
    return room_for(total, block, 0u, false, "a shortfall");
}

bool moy_mem_post_pages(size_t total) {
    ensure();
    return room_for(total, 0u, 0u, true, "a shortfall of pages");
}

void moy_mem_poster(bool (*post)(void (*fn)(void *arg), void *arg)) {
    ensure();
    M.post = post;
}

// -- the runs ------------------------------------------------------------------

int moy_mem_need(uint32_t row, size_t total, size_t block) {
    ensure();
    lock();
    uint32_t i;
    row_t *r = row_at(row, &i);
    int rc = r == NULL ? MOY_MEM_STALE
        : r->kind == MOY_MEM_CACHE || ((uint64_t)total >> 32) != 0u ? MOY_MEM_BAD : MOY_MEM_OK;
    if (rc == MOY_MEM_STALE) {
        say("moy_mem: a need of %u bytes for row %u, which is no live "
            "row: make it with moy_mem_row", (unsigned)total, (unsigned)row);
    } else if (rc == MOY_MEM_BAD) {
        say("moy_mem: a need for '%s': a run's row (no cache) "
            "needs at most %u bytes", r->tag, (unsigned)UINT32_MAX);
    } else if (total == 0u) {
        r->need = 0u;               // met: what is left goes back, the row still a run's
    }
    unlock();
    if (rc != MOY_MEM_OK || total == 0u) {
        return rc;
    }
    char who[MOY_MEM_TAG + 3u];
    lock();
    snprintf(who, sizeof who, "'%s'", r->tag);
    unlock();
    if (!room_for(total, block, i, false, who)) {
        lock();
        M.st.refused++;
        unlock();
        return MOY_MEM_NOMEM;
    }
    lock();
    r = row_at(row, NULL);
    if (r != NULL) {
        r->need = (uint32_t)total;
        r->at = r->bytes + r->charge + r->pending;
        if (!r->run) {
            r->run = 1u;
            __atomic_add_fetch(&M.runs, 1, __ATOMIC_RELAXED);
        }
    }
    unlock();
    return r != NULL ? MOY_MEM_OK : MOY_MEM_STALE;
}

void moy_mem_need_end(uint32_t row) {
    lock();
    row_t *r = row_at(row, NULL);
    if (r != NULL && r->run) {
        r->run = 0u;
        r->need = 0u;
        __atomic_sub_fetch(&M.runs, 1, __ATOMIC_RELAXED);
    }
    unlock();
}

uint32_t moy_mem_epoch(void) {
    return __atomic_load_n(&M.epoch, __ATOMIC_ACQUIRE);
}

void moy_mem_chaos(int mode) {
    ensure();
    M.chaos = mode;
    M.none_n = 0u;
}

// -- the heap ------------------------------------------------------------------

void moy_mem_heap_reserve(size_t keep, size_t lent, size_t step) {
    ensure();
    lock();
    M.keep = keep;
    M.lent = lent;
    M.step = step;
    unlock();
}

bool moy_mem_heap_lent(void) {
    return __atomic_load_n(&M.runs, __ATOMIC_RELAXED) > 0;
}

// What a run's row has still to take of its reservation: its need less what
// it has taken since the need was made.
static uint32_t left(const row_t *r) {
    if (!r->live || !r->run) {
        return 0u;
    }
    uint32_t now = r->bytes + r->charge + r->pending;
    uint32_t drawn = now > r->at ? now - r->at : 0u;
    return r->need > drawn ? r->need - drawn : 0u;
}

// What every run but row index `but` has still to take. Read without the
// lock, as THE HEAP's room is: a figure a take moves meanwhile is a step
// behind, never torn.
static size_t reserved(uint32_t but) {
    size_t sum = 0u;
    for (uint32_t i = 1u; i < M.nrows; i++) {
        if (i != but) {
            sum += left(&M.rows[i]);
        }
    }
    return sum;
}

static size_t reserve(void) {
    return moy_mem_heap_lent() ? M.lent + reserved(0u) : M.keep;
}

static size_t psram_free(void) {
    return M.ops->free_total != NULL ? M.ops->free_total() : SIZE_MAX;
}

static size_t psram_largest(void) {
    return M.ops->largest != NULL ? M.ops->largest() : SIZE_MAX;
}

size_t moy_mem_heap_room(void) {
    ensure();
    size_t free = psram_free(), keep = reserve(), big = psram_largest();
    size_t room = free > keep ? free - keep : 0u;
    return big < room ? big : room;
}

void *moy_mem_heap_area(size_t n) {
    return take(moy_mem_kind_row(MOY_MEM_HEAP), n, 0u, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK,
                (uint32_t)(uintptr_t)__builtin_return_address(0), false);
}

// One growth's asks: as much of `want` as the reserve leaves, as pages; then
// one block of PSRAM's largest, read only then, for reading it walks every
// block of PSRAM; then `needed` alone. NULL where the reserve leaves less than
// `needed` or no ask is given.
static void *grow_once(size_t needed, size_t want, size_t *got, uint32_t ra) {
    size_t free = psram_free(), keep = reserve();
    size_t room = free > keep ? free - keep : 0u;
    if (room < needed) {
        return NULL;
    }
    size_t n = want > needed ? want : needed;
    n = n < room ? n : room;
    size_t tried = SIZE_MAX;
    for (int k = 0; k < 3; k++) {
        size_t ask = k == 0 ? n : k == 1 ? psram_largest() : needed;
        if (ask < needed || ask >= tried) {
            continue;
        }
        tried = ask;
        void *p = take(moy_mem_kind_row(MOY_MEM_HEAP), ask, 0u,
                       MOY_KMEM_PSRAM | MOY_KMEM_PAGES, ra, true);
        if (p != NULL) {
            *got = ask;
            return p;
        }
    }
    return NULL;
}

void *moy_mem_heap_grow(size_t needed, size_t want, size_t *got) {
    uint32_t ra = (uint32_t)(uintptr_t)__builtin_return_address(0);
    ensure();
    *got = 0u;
    bool drops = on_vm();
    if (drops && M.chaos == MOY_MEM_CHAOS_DROP) {
        drop_all();
    }
    void *p = grow_once(needed, want, got, ra);
    while (p == NULL && drops && drop_one(needed, reserve(), true)) {
        p = grow_once(needed, want, got, ra);
    }
    if (p != NULL) {
        return p;
    }
    size_t free = psram_free(), keep = reserve();
    lock();
    M.st.refused++;
    if (free < keep || free - keep < needed) {
        say("moy_mem: the gc heap's growth of %u bytes is past the "
            "reserve: PSRAM has %u free and %u stay the C side's%s; free what the "
            "console holds", (unsigned)needed, (unsigned)free, (unsigned)keep,
            moy_mem_heap_lent() ? ", a run's reservation among them" : "");
    } else {
        say("moy_mem: the gc heap's growth of %u bytes found neither "
            "the pages nor a block for it (free %u, largest %u); free what the console "
            "holds", (unsigned)needed, (unsigned)free, (unsigned)psram_largest());
    }
    unlock();
    return NULL;
}

// -- reading -------------------------------------------------------------------

uint32_t moy_mem_held(uint8_t kind) {
    ensure();
    lock();
    uint32_t n = kind < MOY_MEM_KINDS ? kind_held(kind) : 0u;
    unlock();
    return n;
}

uint32_t moy_mem_row_bytes(uint32_t row) {
    ensure();
    lock();
    row_t *r = row_at(row, NULL);
    uint32_t n = r == NULL ? 0u : r->bytes + r->charge;
    unlock();
    return n;
}

const char *moy_mem_why(void) {
    return M.why;
}

const char *moy_mem_kind_name(uint8_t kind) {
    return kind < MOY_MEM_KINDS ? KIND_NAMES[kind] : NULL;
}

void moy_mem_stats(moy_mem_stats_t *out) {
    ensure();
    lock();
    *out = M.st;
    out->table_cap = M.cap;
    out->table_used = M.used;
    for (uint32_t c = 0u; M.caches != NULL && c < MOY_MEM_CACHES; c++) {
        if (M.caches[c].p != 0u) {
            const cache_t *k = &M.caches[c];
            size_t held = k->paged && M.ops->held != NULL
                ? M.ops->held((const void *)k->p, k->n) : k->n;
            uint32_t n = (uint32_t)(held > k->n ? held : k->n);
            out->caches++;
            out->cache_bytes += n;
            if (k->holds == 0u) {
                out->spare_bytes += n;
                out->spare_pages += k->paged ? n : 0u;
            }
        }
    }
    out->reserved = (uint32_t)reserved(0u);
    out->runs = (uint32_t)__atomic_load_n(&M.runs, __ATOMIC_RELAXED);
    out->reserve = (uint32_t)reserve();
    out->step = (uint32_t)M.step;
    unlock();
    out->psram_free = M.ops->free_total ? (uint32_t)M.ops->free_total() : 0u;
    out->psram_largest = M.ops->largest ? (uint32_t)M.ops->largest() : 0u;
}

void moy_mem_each(void (*fn)(const moy_mem_block_t *b, void *ctx), void *ctx) {
    ensure();
    lock();
    for (uint32_t s = 0; s < M.cap; s++) {
        const ent_t *e = &M.tab[s];
        if (e->p == 0u) {
            continue;
        }
        uint32_t i = ROW_OF(e->nr);
        uint32_t c = i != 0u && M.rows[i].kind == MOY_MEM_CACHE ? cache_slot(e->p) : UINT32_MAX;
        moy_mem_block_t b = { e->p, BYTES_OF(e->nr), e->ra, i != 0u ? handle_of(i) : 0u,
                              c != UINT32_MAX && M.caches[c].holds == 0u };
        fn(&b, ctx);
    }
    unlock();
}

#ifndef MOY_ON_BOARD
// The host's tests (moy_mem_host.c): the ledger made again over `ops` (NULL:
// the platform's), every row and entry forgotten, and whether a call is
// inside the lock.
void moy_mem_host_remake(const moy_mem_ops_t *ops, uint32_t entries) {
    lock();
    const moy_mem_ops_t *old = M.ops;
    ent_t *tab = M.tab;
    cache_t *caches = M.caches;
    row_t *rows = M.rows != s_standing ? M.rows : NULL;
    memset(&M, 0, sizeof M);
    __atomic_store_n(&s_state, 0, __ATOMIC_RELEASE);
    unlock();
    if (old != NULL) {
        if (tab != NULL) {
            old->free(tab);
        }
        if (caches != NULL) {
            old->free(caches);
        }
        if (rows != NULL) {
            old->free(rows);
        }
    }
    (void)ensure_with(ops, entries);
}

bool moy_mem_host_locked(void) {
    return s_locked;
}

// The host's tests: the caller stands in for a task that is not the VM's.
void moy_mem_host_elsewhere(bool yes) {
    M.elsewhere = yes;
}

// The host's tests: a poster that serves a shortfall at once, as the VM's
// task would (`on`), or none.
static bool host_post(void (*fn)(void *arg), void *arg) {
    bool was = M.elsewhere;
    M.elsewhere = false;
    fn(arg);
    M.elsewhere = was;
    return true;
}

void moy_mem_host_poster(bool on) {
    M.post = on ? host_post : NULL;
}

// The host's tests: the next drop in the order made now, whatever room
// there is; whether there was one.
bool moy_mem_host_drop_next(void) {
    lock();
    uint32_t c = victim();
    if (c != UINT32_MAX) {
        drop_at(c);
    }
    unlock();
    return c != UINT32_MAX;
}
#endif
