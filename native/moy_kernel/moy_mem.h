// moy_mem: the PSRAM ledger, the one owner of PSRAM (native/moy_kernel/memory_budget.md).
//
// ROWS. A row is an owner of PSRAM: the kernel, a run, a service, the media
// service, a lane set, the glass, a cache. It holds its KIND, its CLASS, a
// tag, and its bytes: the blocks booked to it and what it is CHARGED beyond
// them (a pthread stack, a service's declared figure). Each kind has a
// standing row (moy_mem_kind_row), made with the ledger; a run or a service
// makes a row of its own (moy_mem_row) and ends it (moy_mem_end) once it
// holds nothing.
//
// BLOCKS. The block table is an open-addressed hash on the address, sized at
// init for PSRAM over MOY_MEM_ROW_MIN plus MOY_MEM_TABLE_EXTRA, so it cannot
// fill while PSRAM has room; its high-water mark is a stat. An entry is a
// block's address, its bytes, its row and the return address of the call
// that made it. moy_kalloc books every PSRAM block of MOY_MEM_ROW_MIN or more
// to the KERNEL row and every internal one to no row (the `sram` census's
// sites, moy_kmem.h); a take books its block whatever its size. A board
// without PSRAM keeps no table: its rows are counters, the standing ones
// alone (a row asked there is refused), static, no heap block.
//
// THE CAPS are THE SHARES' lines (native/moy_play/moy_play.h): a take or a
// charge of MEDIA, RINGS, ELF or LANES past its kind's cap on the line in use
// is refused, and an ABSENT row refuses every one; PROCS, which admission and
// the scheduler read, is counted and never refused (a take past it is a stat,
// `over`); the other kinds have no cap. With no line nothing is refused.
//
// THE LOCK. One mutex, a leaf: nothing else is taken while it is held and
// nothing allocates under it. A take reserves its bytes in its row under the
// lock, allocates outside it, and books or undoes them under it. A function
// passed to moy_mem_each runs under it and must neither allocate nor lock.
// Nothing here runs from an ISR or a timer callback.
//
// THE HEAP. The gc heap's areas are blocks of the HEAP row, taken as pages
// (native/moy_pages/moy_pages.h) where the board has a window, so a growth
// needs free 64 KB-aligned runs, not one contiguous block. MicroPython takes
// its first area through MP_PLAT_ALLOC_HEAP (moy_mem_heap_area), grows in
// gc_try_add_heap after GC_EXIT (moy_mem_heap_grow), cuts a lent area's
// free tail (moy_mem_resize) and frees an area through MP_PLAT_FREE_HEAP
// (moy_mem_give): tools/patch_gc_ledger.py and tools/patch_gc_shrink_tail.py.
// A growth leaves the C side the RESERVE: the board's desk figure (`keep`,
// MOYBYTE_GC_SPLIT_KEEP) while no run reserves, and its `lent` figure
// (MOYBYTE_GC_SPLIT_LENT) plus what the runs have still to take while one
// does (THE RUNS). A growth that would leave less, or that PSRAM cannot give
// `needed` bytes of, is refused whole: never an area too small to hold the
// request that grew it.
//
// THE RUNS. A run's need is a reservation (moy_mem_need): the caches its
// load's takes would drop are dropped first, until PSRAM has its total free
// beside what other runs have still to take, and a block of its largest;
// then the row holds it. What the row takes from then on draws it down, and
// neither the heap nor a cache may grow into what is left: both are held to
// the reserve, which counts it. A row's need is met (moy_mem_need with 0)
// when its load is answered, since the blocks a runtime makes past the
// ledger (WAMR's own) draw nothing down; the row reserves, and the reserve
// stays the lent figure, until moy_mem_need_end or its moy_mem_end.
//
// THE SHORTFALL. Growth nobody declared -- a Lua chunk, a compiled run's
// memory.grow, a run with no declared memory -- asks moy_mem_post when the
// heap refuses it, then tries once more. On the VM's task the drops are made
// in place; on another task the shortfall is posted to the VM's task through
// the poster the kernel gives the ledger (moy_mem_poster: a session's own
// handshake, else moy_vmq's hop, after the compiled frame the VM's task is
// blocked in returns), the caller waiting for the drops. With no poster, or
// one that cannot reach the VM's task in the runaway watch's bound, it is
// refused.
//
// THE CACHES (memory_budget.md, 4.4). A cache is one block of the CACHE
// row whose loss costs its holder a repaint or a re-read: its ORDER (the drop
// order below), its HOLDS and its owner's DROP function. A cache is made only
// from HEADROOM: where PSRAM free, less its bytes, stays at or above the
// reserve plus one growth step, and within two steps of that line where the
// largest free block stays a step as well (moy_mem_cache; NULL is a refusal,
// counted, and the holder draws without it). A block another row holds is
// made a cache where it stands (moy_mem_cache_of: the glass's pool, a parked
// window's stamp), with no headroom asked: it exists already.
//
// THE DROPS. When a required take or a growth of the heap finds no room on
// the VM's task (moy_mem_vm), the ledger drops caches in the drop order,
// oldest first within an order, never a held one, one at a time with the
// allocation asked again after each: the allocation is the fit test. It
// stops when the unheld caches hold less than the shortfall, or when only
// contiguity is short and every one left is pages whose runs, the pieces its
// drop gives back, are shorter than the block asked for. A drop is chosen under the lock and run after it: the
// cache leaves the table, its owner's drop function runs (C that allocates
// nothing and takes no lock: it marks what the cache backed as gone and
// neuters its views), the block is freed and the EPOCH moves, which the
// console's frame gate reads as dirty. A take on any other task, and every
// quiet take (moy_mem_try, a growth's smaller asks), drops nothing: growth
// nobody declared posts its shortfall to the VM's task (THE SHORTFALL).
//
// THE CHAOS LEVER (moy_mem_chaos, the guards of memory_budget.md 7): DROP
// drops every unheld cache at each required take and growth on the VM's
// task; REFUSE refuses every cache moy_mem_cache is asked for.
//
// A refusal sets the ledger's last reason (moy_mem_why): the row, the bytes,
// what stood in the way and the fix.

#ifndef MOY_MEM_H
#define MOY_MEM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// The kinds. The first five are THE SHARES' rows, index for index.
enum {
    MOY_MEM_PROCS = 0, MOY_MEM_MEDIA = 1, MOY_MEM_RINGS = 2, MOY_MEM_ELF = 3,
    MOY_MEM_LANES = 4, MOY_MEM_HEAP = 5, MOY_MEM_GLASS = 6, MOY_MEM_BUFS = 7,
    MOY_MEM_KERNEL = 8, MOY_MEM_CACHE = 9, MOY_MEM_UI = 10, MOY_MEM_KINDS = 11,
};

// The classes: a REQUIRED row is memory something cannot run without, a
// CACHE row memory whose loss costs a repaint or a re-read. A row's class is
// its kind's: CACHE rows are caches, every other kind is required.
enum { MOY_MEM_REQUIRED = 0, MOY_MEM_CACHED = 1 };

enum {
    MOY_MEM_OK = 0,
    MOY_MEM_FIT = 1,            // past its kind's cap, or the kind absent
    MOY_MEM_NOMEM = 2,          // the heap gave nothing
    MOY_MEM_STALE = 3,          // no such row, or no such block
    MOY_MEM_FULL = 4,           // the row table or the block table is full
    MOY_MEM_HELD = 5,           // a row ended while it still holds bytes
    MOY_MEM_BAD = 6,            // an argument no row could take
};

// The drop order (memory_budget.md 4.4), first dropped first.
enum {
    MOY_MEM_POOL = 0,           // the glass's pool: exempt from headroom up to its bound
    MOY_MEM_STAMP = 1,          // a parked window's stamp
    MOY_MEM_SNAPSHOT = 2,       // an overlay's snapshot
    MOY_MEM_RETAINED = 3,       // the home's retained frame
    MOY_MEM_HELD_PAGE = 4,      // a modal's held page
    MOY_MEM_BACKDROP = 5,       // the drag backdrop
    MOY_MEM_STRIP = 6,          // the bar's strip
    MOY_MEM_BAKE = 7,           // the wallpaper's bake
    MOY_MEM_COVER = 8,          // a shelf cover
    MOY_MEM_LETTERS = 9,        // letters filled from their outlines (moy_path.c)
    MOY_MEM_ORDERS = 10,
};

enum { MOY_MEM_CHAOS_OFF = 0, MOY_MEM_CHAOS_DROP = 1, MOY_MEM_CHAOS_REFUSE = 2 };

#define MOY_MEM_CACHES 256u             // caches at once
#define MOY_MEM_ROW_MIN 4096u           // moy_kalloc's smallest booked PSRAM block
#define MOY_MEM_TABLE_EXTRA 512u        // entries beyond PSRAM / ROW_MIN: internal blocks, small takes
#define MOY_MEM_ROWS 64u                // rows at once, the standing ones included
#define MOY_MEM_TAG 11u
#define MOY_MEM_BLOCK_MAX ((1u << 25) - 1u)   // the most bytes one block may hold
// A bytes, bytearray or array this big or bigger that the shell keeps is a
// BUFS block (moy_mem.buf), never a gc-heap object (memory_budget.md, decision
// 8); tools/patch_gc_big.py counts the ones made on the gc heap.
#define MOY_MEM_GC_BIG 8192u

// The heap the ledger books against: the board's (moy_kmem.c) or a host's
// stand-in. `alloc` places a block as moy_kalloc's flags name (moy_kmem.h,
// MOY_KMEM_PAGES included), aligned to `align` (0: the heap's own);
// `free_total` and `largest` read PSRAM (NULL: unknown); `internal` says a
// block is internal SRAM; `resize` makes a block hold `n` bytes where it
// stands and returns it, or NULL with the block as it was (NULL: nothing is
// resized); `page_room` reads the bytes a block of pages could be made of
// now (moy_pages_room; NULL: the free bytes); `held` reads the heap bytes a
// block of pages of `n` bytes takes while it lives, its runs' tails and the
// fronts they keep with its own (moy_pages_held; NULL: `n`).
typedef struct {
    void *(*alloc)(size_t n, size_t align, unsigned kmem_flags);
    void (*free)(void *p);
    size_t (*free_total)(void);
    size_t (*largest)(void);
    bool (*internal)(const void *p);
    void *(*resize)(void *p, size_t n);
    bool (*paged)(const void *p);       // a block made as pages (NULL: none is)
    size_t (*page_room)(void);
    size_t (*held)(const void *p, size_t n);
} moy_mem_ops_t;

typedef struct {
    uintptr_t addr;
    uint32_t bytes, ra;
    uint32_t row;               // its row's handle, 0 for an internal block
    bool spare;                 // a cache nobody holds: the ledger may drop it
} moy_mem_block_t;

typedef struct {
    uint32_t psram_free, psram_largest;  // the heap now, 0 where unknown
    uint32_t table_cap, table_used, table_high;
    uint32_t rows, rows_high;
    uint32_t refused;           // takes and charges refused, every reason
    uint32_t over;              // PROCS takes past its cap: counted, not refused
    uint32_t cache_refused;     // caches refused for want of headroom
    uint32_t drops, drop_bytes; // caches given back to make room
    uint32_t strays;            // gives of a block the table has no entry for
    uint32_t stale;             // entries a new block at the same address replaced
    // The caches now, held ones included, and the heap bytes they take: a
    // cache of pages with what its runs hold beside its own bytes (`held`),
    // so the heap's free bytes and these move by the same amount when a
    // cache is made or dropped.
    uint32_t caches, cache_bytes;
    uint32_t posts;             // shortfalls posted to the VM's task
    uint32_t reserved;          // what the runs have still to take of their needs
    uint32_t runs;              // rows that reserve now (THE RUNS)
    uint32_t reserve;           // the reserve now: the desk's figure, or the lent one and the runs'
    uint32_t step;              // the heap's growth step, which a cache leaves above the reserve
    // What the drops could give back now: of `cache_bytes`, the caches nobody
    // holds, and those of them made of pages, which come back as whole ones.
    uint32_t spare_bytes, spare_pages;
} moy_mem_stats_t;

// The ledger made over `ops` with a block table of `entries` (0: none, a
// board without PSRAM). A second call changes nothing. Until it is made the
// host's C library stands in (moy_mem_host.c), so the host and the browser
// count without a call.
int moy_mem_init(const moy_mem_ops_t *ops, uint32_t entries);

uint32_t moy_mem_row(uint8_t kind, const char *tag);    // a row's handle, 0 refused
uint32_t moy_mem_kind_row(uint8_t kind);                // the kind's standing row
int moy_mem_end(uint32_t row);                          // OK, STALE, or HELD
void *moy_mem_take(uint32_t row, size_t n, size_t align, unsigned kmem_flags);
// A take that counts no refusal, for a caller that frees room and asks
// again with moy_mem_take (moy_mem.buf, which collects in between).
void *moy_mem_try(uint32_t row, size_t n, size_t align, unsigned kmem_flags);
int moy_mem_give(void *p);                              // OK, or STALE: not freed
int moy_mem_charge(uint32_t row, size_t n);             // OK, FIT or STALE
void moy_mem_uncharge(uint32_t row, size_t n);

// The block at `p` holding `n` bytes where it stands, its row's bytes moved
// with it: `p`, or NULL (the block as it was, the reason in moy_mem_why).
void *moy_mem_resize(void *p, size_t n);

// THE HEAP's calls. The reserve's two figures and the growth step, from the
// board at boot (all 0 until then: no reserve); whether a run reserves now,
// so the reserve is the lent figure (THE RUNS).
void moy_mem_heap_reserve(size_t keep, size_t lent, size_t step);
bool moy_mem_heap_lent(void);
// The bytes one growth could take now: PSRAM's free bytes less the reserve,
// at most its largest block. A pure query, for gc_info under the gc's mutex.
size_t moy_mem_heap_room(void);
// The VM's first area: a HEAP block of exactly `n` bytes, or NULL.
void *moy_mem_heap_area(size_t n);
// A grown area of at least `needed` and at most `want` bytes, its size in
// *got: as much of `want` as the reserve and PSRAM allow, as pages where
// the board has them. NULL where not even `needed` can be had.
void *moy_mem_heap_grow(size_t needed, size_t want, size_t *got);

// A block another allocator of the ledger made (moy_kalloc, moy_pages)
// booked to `row`, and taken off the table again (its row, 0 for none).
// Booking never refuses: the block exists. FULL where the table is.
int moy_mem_book(uint32_t row, void *p, size_t n, uint32_t ra);
uint32_t moy_mem_unbook(void *p);
int moy_mem_move(void *p, uint32_t row);                // a block to another row
uint32_t moy_mem_ra_of(const void *p);                  // its caller, 0 for none
uint32_t moy_mem_row_of(const void *p);                 // its row, 0 for none
uint32_t moy_mem_bytes_of(const void *p);               // the bytes asked, 0 for none
// Every block of `row` given back (the VM's end, for its BUFS row): how many.
uint32_t moy_mem_give_row(uint32_t row);

// THE CACHES' calls. A cache of `n` bytes of `order`, placed as `kmem_flags`
// name, aligned to 64 bytes: NULL where headroom refuses it (the reason in
// moy_mem_why). `drop(ctx)` runs when the ledger drops it.
void *moy_mem_cache(uint8_t order, size_t n, unsigned kmem_flags,
                    void (*drop)(void *ctx), void *ctx);
// Whether a cache of `n` bytes would be made now, asked by a holder that was
// refused one: neither counted nor named. No for a size the heap had no
// block for, until PSRAM has more bytes free than then.
bool moy_mem_cache_fits(size_t n);
// A booked block made a cache of `order` where it stands, or a cache made a
// block of `row` again: OK, STALE (no such block, or no such cache: it was
// dropped), FULL (no cache slot) or BAD.
int moy_mem_cache_of(void *p, uint8_t order, void (*drop)(void *ctx), void *ctx);
int moy_mem_uncache(void *p, uint32_t row);
void moy_mem_hold(void *cache);         // a held cache is never dropped
void moy_mem_unhold(void *cache);
bool moy_mem_cached(const void *p);     // a live cache
uint32_t moy_mem_epoch(void);           // moved by every drop; compare with !=
bool moy_mem_whole(void);               // PSRAM has a free piece of a heap's growth step
// The drops a load's own takes would make, made before it: unheld caches in
// the drop order until PSRAM has `total` bytes free and a block of `block`,
// on the VM's task; whether it has them now (an admission's fit check).
bool moy_mem_room(size_t total, size_t block);
// One step of THE DROPS for a fit check that reads its own room (a load's
// usable PSRAM: moy_wasm_footprint.h's moy_wasm_usable, which counts pages
// for its `pages` part): the next unheld cache in the drop order dropped, on
// the VM's task, for a load of `total` bytes. False where nothing was
// dropped: another task, no unheld cache, the caches left cannot make
// `total`, or (with `pages` false) PSRAM has `total` free and every unheld
// cache is pages, whose drop gives back no contiguous block.
bool moy_mem_drop(size_t total, bool pages);
void moy_mem_chaos(int mode);           // MOY_MEM_CHAOS_*

// THE RUNS' calls. Row `row` reserves `total` bytes with a block of `block`
// once the drops make room for them: OK; NOMEM (nothing reserved, the reason
// in moy_mem_why); STALE; BAD (a cache row, or past 4 GB). With
// `total` 0 its need is met: what is left of it goes back and the row still
// reserves. moy_mem_need_end: the run is over, the row reserves no more.
int moy_mem_need(uint32_t row, size_t total, size_t block);
void moy_mem_need_end(uint32_t row);
// THE SHORTFALL's calls: whether PSRAM has `total` bytes free beside the
// runs' reservations and a block of `block`, after the drops the VM's task
// made for them (posted to it from another task, the caller waiting); and
// the kernel's way to reach that task: `post(fn, arg)` runs fn(arg) on it
// and returns once it has, or false where it cannot. moy_mem_post_pages:
// the same for a block of `total` bytes made of pages, which the free bytes
// hold only as whole pages (`page_room`).
bool moy_mem_post(size_t total, size_t block);
bool moy_mem_post_pages(size_t total);
void moy_mem_poster(bool (*post)(void (*fn)(void *arg), void *arg));
// The calling task is the VM's from now on: the one task that drops.
void moy_mem_vm(void);

uint32_t moy_mem_held(uint8_t kind);                    // a kind's rows, bytes and charges
uint32_t moy_mem_row_bytes(uint32_t row);
const char *moy_mem_why(void);
void moy_mem_stats(moy_mem_stats_t *out);
// Every booked block, under the lock: `fn` neither allocates nor locks.
void moy_mem_each(void (*fn)(const moy_mem_block_t *b, void *ctx), void *ctx);
const char *moy_mem_kind_name(uint8_t kind);

#endif // MOY_MEM_H
