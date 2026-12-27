// The glass's off-heap buffers and their owners (#224 sprint 3). Canvases are
// moy_canvas.h's rows over these.
//
// Every buffer a canvas draws into or reads from outside the VM's heap is a row
// of kind BUF: its bytes, its ROLE (what it is for), its ORIGIN (where its
// bytes came from, which decides what giving it back does), the OWNER it is on
// loan to and a HOLDER tag the client sets (the canvas or image it backs).
// Owners are rows of kind OWNER, minted by whatever starts a lifetime (a cart
// run, the wallpaper, a canvas's map cache, the Paint document) and ended when
// it ends: ending one returns every loan, and the generation in its handle
// keeps a recycled lifetime from returning another's.
//
// THE POOL is the set of free BUF rows, keyed by byte size: a layer a dead
// owner gave back waits there for the next owner's layer of its size, up to the
// pool's bound in bytes; above it a released buffer is freed, and a buffer on
// loan to no owner (a window's) neither goes there nor comes from there. Each pooled row is a
// ledger cache of the first drop order (MOY_GLASS_POOL_ORDER), made where its
// bytes stand, so no headroom is asked of it. NOMEM from the allocator, once
// the ledger has dropped what it could, is the binding's to answer.
//
// THE LEDGER. Every buffer's bytes are booked in the PSRAM ledger
// (native/moy_kernel/moy_mem.h) by the pixel allocator, under its USE: a row
// on loan to a cart-class owner is cart memory, gone with the run; every
// other row is the glass's own. A CACHE row is one the ledger may drop
// (moy_buf_cache, or moy_buf_keep on a row made otherwise): its drop
// (moy_glass_dropped, which the binding hands the ledger) points every canvas
// drawing into it at nowhere, ends the row as a release does, and tells the
// binding (moy_glass_on_gone), which neuters the row's views.
//
// WHAT IS A ROW: every off-heap buffer a canvas holds -- the game and system
// canvases, a cart's small canvas, layers, the pool, bakes, scratches (the
// view's, the fold's snapshot), the bar's strip cache,
// every window buffer the P4 desk mints, and the rotated compositor's two
// paint buffers, held for the console's life. The DSI scan buffers are
// moy_dsi's own. A kinded table holds 256 rows; FULL on BUF is a loud
// MemoryError in the binding, never a silent fallback.
//
// Every byte of the tables comes from the moy_htab_mem_t the glass is made
// with (PSRAM on a board), every pixel byte from its moy_glass_px_t.

#ifndef MOY_BUF_H
#define MOY_BUF_H

#include <stddef.h>
#include <stdint.h>

#include "moy_htab.h"

enum {
    MOY_GLASS_OK = MOY_HTAB_OK,
    MOY_GLASS_STALE = MOY_HTAB_STALE,
    MOY_GLASS_FULL = MOY_HTAB_FULL,
    MOY_GLASS_NOMEM = MOY_HTAB_NOMEM,
    MOY_GLASS_BAD = 4,          // an argument no row could take
};

// What a buffer is for.
enum {
    MOY_ROLE_LAYER = 1,         // a canvas's pixels: a layer, a window, a run canvas
    MOY_ROLE_BAKE = 2,          // an image's pixels: its RGB565 bake, a run's decoded picture
    MOY_ROLE_SCRATCH = 3,       // the view crop, the fold's snapshot, a put-aside game's picture
    MOY_ROLE_CACHE = 4,         // the bar's strip, the map cache
    MOY_ROLE_PAINT = 5,         // a compositor's own paint buffers
    MOY_ROLE_POOL = 6,          // a free row in the pool
};

// Where a buffer's bytes came from.
enum {
    MOY_ORIGIN_HEAP = 0,        // the VM's heap: the binding holds the bytes
    MOY_ORIGIN_POOL = 1,        // a pooled buffer, re-lent
    MOY_ORIGIN_ALLOC = 2,       // the pixel allocator, fresh
};

// Whose memory an owner's loans are.
enum {
    MOY_CLASS_KERNEL = 0,
    MOY_CLASS_CART = 1,
};

// What a buffer is to the ledger, which the pixel allocator books it under.
enum {
    MOY_USE_KERNEL = 0,         // the glass's own: GLASS
    MOY_USE_CART = 1,           // on loan to a cart-class owner: PROCS
    MOY_USE_CACHE = 2,          // role CACHE: CACHE
};

// The pool's drop order: the ledger's first (moy_mem.h, MOY_MEM_POOL).
#define MOY_GLASS_POOL_ORDER 0u

#define MOY_GLASS_ROWS 256u         // each of the glass's kinded tables
#define MOY_OWNER_TAG 15u

typedef struct {
    // n zeroed bytes, 64-byte aligned and DMA-reachable, booked under `use`,
    // or NULL.
    void *(*alloc)(size_t n, uint8_t use);
    void (*release)(void *p, size_t n);
    // A buffer booked under another use: lent from the pool, or a cache made
    // required again.
    void (*reuse)(void *p, uint8_t use);
    // n zeroed bytes as above made a ledger cache of `order` whose drop is
    // moy_glass_dropped(ctx), or NULL: no headroom.
    void *(*cache)(size_t n, uint8_t order, void *ctx);
    // An allocated buffer made such a cache where it stands: MOY_GLASS_OK or
    // MOY_GLASS_FULL.
    int (*keep)(void *p, uint8_t order, void *ctx);
    // The pixel heap's free total and its largest free block, for the census.
    size_t (*free_total)(void);
    size_t (*largest)(void);
} moy_glass_px_t;

typedef struct {
    uint8_t *px;                // NULL for a HEAP row
    uint32_t nbytes;
    uint32_t owner;             // OWNER handle, or 0: the kernel's
    uint32_t holder;            // the client's tag
    uint8_t role;
    uint8_t origin;
    uint8_t pad[2];
} moy_buf_row_t;

typedef struct {
    char tag[MOY_OWNER_TAG + 1u];
    uint32_t loans;
    uint8_t cls;
} moy_owner_row_t;

// The counts the census and the gate read.
typedef struct {
    uint32_t rows;                      // live BUF rows, the pool's included
    uint32_t peak;                      // the most there have been at once
    uint32_t pool_rows;
    uint32_t pool_bytes;
    uint32_t pool_bound;
    uint32_t heap_rows;                 // HEAP-origin rows: the gate wants 0
    uint32_t heap_bytes;
    uint32_t owners;
    uint32_t px_free;                   // the pixel heap now
    uint32_t px_largest;
} moy_glass_stats_t;

// The glass's state, once per image: the tables are made at the first call.
// `pool_bound` is the pool's most bytes (MOY_GLASS_POOL_BYTES on a board).
int moy_glass_init(const moy_htab_mem_t *mem, const moy_glass_px_t *px,
                   uint32_t pool_bound);
// Free every buffer and every table (the host's teardown, the fuzzer's).
void moy_glass_deinit(void);
int moy_glass_ready(void);

void moy_glass_set_pool_bound(uint32_t bytes);  // evicts down to it
void moy_glass_evict(void);                     // frees every pool row
void moy_glass_stats(moy_glass_stats_t *out);

// The KERNEL EPOCH: the kernel's own draws (the idle wake, the saver, the
// parked screen, the floor, the HUD) bump it, and the Python frame gate reads
// a moved epoch as dirty while a buffer it retains still holds the kernel's
// picture. Compare with !=, never >.
uint32_t moy_glass_kernel_epoch(void);
void moy_glass_kernel_bump(void);

// A buffer of `nbytes` on loan to `owner` (0: the kernel's): for an owner's
// layer the pool's free row of that size first, then the allocator (whose take the ledger answers with
// its drops). OK, FULL, NOMEM, STALE (a dead owner) or BAD.
int moy_buf_new(uint32_t *h, size_t nbytes, uint8_t role, uint32_t owner);
// A buffer of `nbytes` the kernel holds as a ledger cache of `order` (moy_mem.h's
// drop order): NOMEM where the ledger refuses it for want of headroom.
int moy_buf_cache(uint32_t *h, size_t nbytes, uint8_t role, uint8_t order);
// Row `h` made a ledger cache of `order` where it stands, or (order -1) a
// required buffer again: OK, FULL (no cache slot) or STALE (the row went:
// a dropped cache).
int moy_buf_keep(uint32_t h, int order);
// The ledger's drop of a cache row (ctx: its handle), and the binding's word
// for it.
void moy_glass_dropped(void *ctx);
void moy_glass_on_gone(void (*gone)(uint32_t h));
// A HEAP row: bytes the binding holds on the VM's heap, counted.
int moy_buf_heap(uint32_t *h, size_t nbytes, uint8_t role, uint32_t owner);
// The row `h` names, or STALE.
int moy_buf_get(uint32_t h, moy_buf_row_t **row);
int moy_buf_set_holder(uint32_t h, uint32_t holder);
// Give the buffer back: a lent layer goes to the pool while the pool has room,
// everything else is freed. OK or STALE.
int moy_buf_release(uint32_t h);

int moy_owner_new(uint32_t *h, const char *tag, uint8_t cls);
int moy_owner_get(uint32_t h, moy_owner_row_t **row);
// Return every loan of `owner` whose role is in `roles` (a mask of 1 << role;
// 0 for every role). OK or STALE.
int moy_owner_reclaim(uint32_t h, uint32_t roles);
// Every loan returned, then the row. OK or STALE.
int moy_owner_end(uint32_t h);
// End every lifetime (the VM stopped: nothing is left to hand a loan back).
void moy_glass_end_owners(void);

// The BUF table's walk: live rows in slot order, for the census and the trace.
uint32_t moy_buf_slots(void);
uint32_t moy_buf_at(uint32_t slot);

#endif // MOY_BUF_H
