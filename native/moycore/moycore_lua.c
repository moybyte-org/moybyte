// A Lua cart's VM over the console, with no MicroPython in it (moycore_lua.h
// has the contract; native/moycore/README.md the allocator's design).

#include "moy_platform.h"

#include "moy_kmem.h"
#include "moy_mem.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#include "lrom.h"                 // a chunk's functions whole (MODIFICATIONS.md, item 7)

#include "moy.h"
#include "moycore_files.h"
#include "moycore_layers.h"
#include "moycore_lua.h"
// The kernel's Player, where the image has it: a headless board's image runs
// no cart, and has no scripts to load.
#if __has_include("moy_play.h")
#include "moy_play.h"
#define LUA_PLAY 1
#else
#define LUA_PLAY 0
#endif
_Static_assert(MOYCORE_LUA_ROM == LUAI_MAXROM, "moycore_lua.h's MOYCORE_LUA_ROM is lrom.h's LUAI_MAXROM");
#include "moycore_run.h"
#include "moycore_superset.h"
#if MOYCORE_UITREE
#include "moycore_uitree.h"
#endif
#include "moycore_scene.h"
#if MOYCORE_WORLD
#include "moycore_world.h"
#endif
#include "moy_codec.h"
#include "moy_img.h"
#include "moy_buf.h"
#include "moy_proc.h"

#define RUN moycore_RUN

#define HOOK(name, ...) moycore_lua_hooks.name(__VA_ARGS__)

// The board allocator, on a board (moy_platform.h); the host/unix/wasm
// builds use plain realloc.
#ifdef MOY_ON_BOARD
#include "esp_heap_caps.h"
#endif
#if defined(__has_include)
// Which REGION a pointer is in, for the allocator census. Its own probe and
// its own INCLUDE: the S3 gets esp_ptr_internal transitively through
// esp_heap_caps.h and the P4 does not, so a probe that tests for the header
// without including it compiles on one board and fails on the other with an
// implicit declaration. (It did.)
#if __has_include("esp_memory_utils.h")
#include "esp_memory_utils.h"
#define MOYCORE_PTR_REGION 1
#endif
#endif

// Internal-SRAM headroom the VM must leave for the WiFi/DMA pools. 48KB at
// boot -- room for a WiFi stack that might start at any moment -- and a
// RUNTIME KNOB: the #66 census showed that on the S3's 269KB internal heap a
// 48KB floor leaves celeste's Lua about 9KB, i.e. 97% PSRAM, which is
// precisely the measured-2x regime the SRAM-first allocator exists to avoid.
// The desk's spine sets a board's own floor (board.toml's [lua]
// desk_floor_kib, moycore's DESK_SRAM_FLOOR) once everything with a boot-time
// internal claim has taken it.
#ifndef MOYCORE_SRAM_FLOOR
#define MOYCORE_SRAM_FLOOR (48 * 1024)
#endif
static size_t g_sram_floor = MOYCORE_SRAM_FLOOR;

// THE BOUND. The floor says how much internal SRAM the VM leaves; the bound
// says how much one run's VM may take, so the speed lever above never
// becomes the board's whole free heap. Measured on the T-Deck (2026-12-11,
// #320), the Lua games' VMs held 6 to 23 KB internal, and Moy Mesh's window,
// an app whose frames are the UI tree's C, 46 KB of the 60 KB free. A game's
// run is held to MOYCORE_SRAM_CAP; an app's, a tool's or a script's to what
// the glue asks (moycore_lua_sram_cap_next: none, device/moycore_glue.py),
// its VM in PSRAM. Each run's row counts its own (sram_live), and the census
// below counts every run's.
#ifndef MOYCORE_SRAM_CAP
#define MOYCORE_SRAM_CAP (48 * 1024)
#endif
static size_t g_sram_cap_next = SIZE_MAX;

// The census the floor is set from: live bytes per region, the peak, and how
// often the floor sent an allocation to PSRAM. Deliberately four numbers where
// moy_lua reports sixteen -- the size-class buckets were for CHOOSING the
// policy and the policy is chosen; these are for confirming it took.
//
// Kept on EVERY build, not just the board ones. Off-board there is one region
// and mc_region calls it region 1, so sram_live and sram_denied read zero --
// but g_live_total is what proves the small-object pool below gives every byte
// back at close, and the only place that check can actually RUN is the desktop
// MicroPython (tests/test_moycore_pool.py). A guard that compiles out on the
// only tier that runs it is not a guard.
static size_t g_live_r[2], g_live_total, g_peak;
static uint32_t g_sram_denied;

// What the RUN had (#211): the low-water mark of free internal SRAM while it
// ran, and whether the floor ever pushed it into the ~2x-slower PSRAM regime.
// Both are read where big_realloc already knows the free figure, so the
// accounting is one compare and NO extra syscall -- a per-frame sample would
// have cost a heap_caps_get_free_size the allocator does not otherwise need.
// The consequence is worth stating: the mark is sampled at the VM's big
// allocations, which is the moment the floor decision is actually made, and
// not between them.
//
// SIZE_MAX means "never sampled", which reports as None -- a run whose Lua
// never allocated big is not a run with zero headroom.
static size_t g_sram_free_min = SIZE_MAX;
static uint8_t g_psram_fallback;
#ifndef MOY_ON_BOARD
// Off-board there is ONE region, so the split above cannot happen and the
// report is None. `sram_sim(bytes)` supplies the free figure the boards read
// from the heap, which is what makes the floor arithmetic and the fallback
// flag testable on the tier the tests run on (tests/test_moycore_pool.py).
// A TEST verb, like pool_check: it cannot exist in a firmware build.
static size_t g_sram_sim;
#endif

static inline int mc_region(const void *p)
{
#ifdef MOYCORE_PTR_REGION
    return esp_ptr_internal(p) ? 0 : 1;
#else
    (void)p;                     // no way to ask: report everything as PSRAM
    return 1;
#endif
}

static inline void census_add(const void *p, size_t n)
{
    if (mc_region(p) == 0) RUN.sram_live += n;
    g_live_r[mc_region(p)] += n;
    g_live_total += n;
    if (g_live_total > g_peak) g_peak = g_live_total;
}

// A freed block's bytes come off the region it was IN, so the caller reads the
// region while the pointer is still valid and passes it here. gcc 12's
// -Wuse-after-free rejects touching a pointer after realloc at all -- even for
// the address-range compare mc_region does, which never dereferences -- and it
// is right that the standard makes the value indeterminate either way.
static inline void census_sub_region(int region, size_t n)
{
    if (region == 0) RUN.sram_live = RUN.sram_live > n ? RUN.sram_live - n : 0;
    g_live_r[region] -= n;
    g_live_total -= n;
}

static inline void census_sub(const void *p, size_t n)
{
    census_sub_region(mc_region(p), n);
}

// The BIG half of the VM's allocator: the system heap, NOT MicroPython's gc
// heap. That is the point -- a cart's whole Lua world stays outside what MP
// sweeps, so cart churn cannot lengthen a shell collect.
//
// INTERNAL SRAM FIRST on the boards, which is not a preference but a measured
// requirement: moy_lua found the all-PSRAM version made the S3's whole _update
// about twice as slow, because the VM's hot working set (the Lua stack, the
// cart's TValue arrays) is latency-bound and the S3's PSRAM is a 120MHz OCT
// bus. Same 48KB headroom floor so the WiFi/DMA pools cannot be starved, and
// the same PSRAM fallback so a big cart still loads, just slower. Off-board
// (host, unix pin, wasm) this is plain realloc.
//
// UNCHANGED by the small-object pool below, and deliberately: the structures
// that measurement was about -- the Lua stack (one StackValue array, over a
// kilobyte for any real cart), a big table's node array, a Proto's code -- are
// all far above the pool's 256-byte ceiling and still land in internal SRAM.
static void *big_realloc(void *ptr, size_t osize, size_t nsize)
{
    if (nsize == 0) {
        if (ptr != NULL) { census_sub(ptr, osize); free(ptr); }
        return NULL;
    }
    // BEFORE the realloc: after it, `ptr` may have been freed, and its region
    // is not readable from an indeterminate value (see census_sub_region).
    int oregion = (ptr != NULL) ? mc_region(ptr) : 0;
    void *np;
#ifdef MOY_ON_BOARD
    int tried_sram = 0;
    np = NULL;
    // The floor is read over the DMA-capable heap THE SRAM BUDGET reads
    // (moy_kmem_sram_free): an S3's 8 KB RTC heap is internal and not DMA,
    // so a floor read over every internal heap left the drivers' heap that
    // much under it, and the radio's start, held to the same floor, refused.
    size_t sram_free = moy_kmem_sram_free();
    if (sram_free < g_sram_free_min) g_sram_free_min = sram_free;
    size_t mine = RUN.sram_live - (ptr != NULL && oregion == 0 ? osize : 0);
    if (sram_free >= nsize + g_sram_floor && mine + nsize <= RUN.sram_cap) {
        tried_sram = 1;
        np = heap_caps_realloc(ptr, nsize, MOY_KMEM_SRAM_CAPS);
    }
    if (np == NULL) {
        if (!tried_sram) g_sram_denied++;   // the FLOOR turned it away, not a
        // failed internal allocation. PSRAM's refusal is growth nobody
        // declared: its shortfall goes to the VM's task, which drops caches
        // for it, and it is asked once more (moy_mem.h, THE SHORTFALL).
        for (int k = 0; np == NULL && (k == 0 || (k == 1 && moy_mem_post(nsize, nsize))); k++) {
            np = heap_caps_realloc(ptr, nsize, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        }
        if (np != NULL) g_psram_fallback = 1;
    }
#else
    if (g_sram_sim) {                       // the host's simulated split
        if (g_sram_sim < g_sram_free_min) g_sram_free_min = g_sram_sim;
        if (g_sram_sim < nsize + g_sram_floor || nsize > RUN.sram_cap) {
            g_sram_denied++;
            g_psram_fallback = 1;
        }
    }
    np = realloc(ptr, nsize);
#endif
    if (np != NULL) {
        if (ptr != NULL) census_sub_region(oregion, osize);
        census_add(np, nsize);
    }
    return np;                       // NULL: Lua runs an emergency GC and retries
}

// -- the small-object pool ---------------------------------------------------
//
// MEASURED on the T-Deck (S3 at 240MHz, VM heap in PSRAM, IDF poisoning off):
// about 9us for one malloc and 2us for one free, because the IDF allocator's
// own control structures sit in PSRAM. That is what a Lua `{}` costs -- 9.7us
// against 0.15us for an empty loop iteration and 0.95us for a function call --
// and a two-field constructor 21us. A PICO-8 port builds a table per vector
// operation and a string key per tile, every tick, and the S3 owes a frame
// every 33ms, so on those carts the ALLOCATOR is the frame.
//
// Every hot Lua object is small: a TValue is 8 bytes here, a hash Node 16, a
// Table 32, a short TString 16 + len, and UpVal / CallInfo / LClosure /
// CClosure all fit inside 100. Eight size classes to 256 bytes cover the
// churn, carved out of chunks by a bump cursor and recycled through a free
// list threaded through the free blocks themselves -- pop and push, no search,
// no coalescing, no per-block header.
//
// NO HEADER because Lua's realloc contract hands the size back: when ptr is
// non-NULL, osize is the size the block was allocated with (it is a type TAG
// only when ptr is NULL, which l_alloc normalises to 0 first). So a block's
// class is a function of osize alone -- and that is exactly why the invariant
// below has to hold absolutely:
//
//     a request of 1..256 bytes is ALWAYS a pool block and never anything
//     else, because the free path has nothing but the size to decide with.
//
// Which is why pool exhaustion returns NULL and lets Lua run its emergency GC
// and retry, rather than falling back to big_realloc: one heap pointer pushed
// onto a free list would be handed out later as a pool block and then leaked
// past close, and one pool pointer passed to free() would be worse.
//
// ONE CLASS PER CHUNK, which is what lets a chunk go BACK. A chunk is aligned
// to its own size, so `p & ~(chunk-1)` is the chunk a block came from in one
// AND; the header there carries that class's free list, its bump cursor and a
// LIVE COUNT, so the free that empties a chunk is the free that returns it --
// O(1) worst case, with no free list to walk, because every entry that could
// point into the chunk IS the chunk's own list. Shared chunks cannot do that
// at any price: measured here, moss moss's parse burst left 6.4MB of chunks
// holding 11KB of live blocks, and one survivor pins the whole chunk.
//
// The price is a floor: a class touched at all holds a chunk, so eight classes
// hold eight chunks. Hence 8KB -- a 64KB floor, and 512 blocks of the
// commonest class have to die together to give one back.
//
// ONE CHUNK SIZE PER RUN. The halving retry runs, but only for the first
// chunk: the mask is what makes the lookup a single AND, and a second size
// would need a second mask. A later chunk that cannot be had returns NULL, and
// Lua's emergency GC does free chunks before the retry.
//
// ONE EMPTY CHUNK IS KEPT BACK, retyped to whatever class asks for the next
// one. Without it, a loop allocating and freeing one block of a class whose
// other chunks are full pays a malloc AND a free every iteration; with it that
// oscillation costs nothing, and two classes oscillating together cost one
// pair per cycle rather than one per allocation.
//
// CHUNKS COME IN SLABS. A heap block of a chunk's size and alignment cannot
// stand beside the next one: the heap's word between two blocks pushes it a
// whole chunk on, and the hole left there holds no chunk. Asked for one by one
// the 177 chunks of Moy Home stood 16 KB apart and PSRAM's largest free block
// fell to 23 KB. A slab is one block of up to MOYCORE_SLAB_MOST chunks side by
// side, a quarter of what the pool holds already, so a small run holds little
// more than it uses and a big one is a few blocks. A chunk that empties is its
// slab's again (`idle`), a new one comes from the oldest slab that has one
// idle, and a slab whose chunks are all idle goes back to the heap.
//
// WHERE THE MEMORY LIVES. Chunks are PSRAM-only, and so are the free-list
// heads -- they live in the chunk header, and what stays in the static
// (internal SRAM) is the per-class CURRENT CHUNK. The header's hot fields are
// its first 32 bytes on purpose: one cache line per active chunk, eight lines
// in the steady state. The blocks stay out of SRAM because giving the VM more
// internal SRAM measured SLOWER -- the rest of the board (WiFi/DMA pools, the
// flush bounce, the poller) starves for it. So the pool never competes with the SRAM floor, and big_realloc's
// SRAM-first policy above is untouched.
//
// MOYCORE_POOL=0 compiles the whole thing out, which is the A/B: the P4 has
// abundant internal SRAM and a different allocator profile, and per-board
// verdicts do not transfer.

#if MOYCORE_POOL

#define POOL_CLASSES 8
#define POOL_MAX     256
static const uint16_t POOL_SZ[POOL_CLASSES] = {16, 32, 48, 64, 96, 128, 192, 256};

#ifndef MOYCORE_POOL_CHUNK
#define MOYCORE_POOL_CHUNK (8 * 1024)
#endif
#define MOYCORE_POOL_CHUNK_MIN (4 * 1024)
#define MOYCORE_SLAB_LEAST 4u          // chunks in a slab, where the heap has room
#define MOYCORE_SLAB_MOST  16u         // ...at most: 128 KB, and `idle`'s bits
// What the heap keeps between two blocks (TLSF's tlsf_alloc_overhead), left out
// of a slab's bytes so that the next one can start where it ends: a chunk's last
// 16 bytes hold no block (g_chunk_usable).
#define MOYCORE_SLAB_WORD  4u

#if !defined(MOY_ON_BOARD) && \
    (defined(__unix__) || defined(__APPLE__) || defined(__EMSCRIPTEN__))
// Declared here rather than reached through a feature macro: which of
// _POSIX_C_SOURCE / _DEFAULT_SOURCE stdlib.h wants depends on the port's -std,
// and the host builds do not agree about it.
extern int posix_memalign(void **memptr, size_t alignment, size_t size);
#endif

typedef struct mc_chunk {
    void            *freed;           // this chunk's free blocks, one class
    uint8_t         *carve;           // the tail nobody has been handed yet
    uint32_t         carve_left;
    uint32_t         live;            // handed out and not yet freed
    uint8_t          cls;             // POOL_CLASSES while it is the spare
    uint8_t          roomed;          // on g_room[cls]
    struct mc_chunk *gnext, *gprev;   // every chunk the pool holds
    struct mc_chunk *rnext, *rprev;   // ...and this class's, those with room
    struct mc_chunk *slab;            // the first chunk of its slab
    // The slab's own, in its first chunk: idle or not, its header stands.
    void            *raw;             // what the heap returned: see slab_new
    struct mc_chunk *snext, *sprev;   // the pool's slabs, the oldest first
    uint16_t         idle;            // a bit for each chunk the pool may take
    uint16_t         chunks;
} mc_chunk;

// Rounded to 16 so every block stays 16-aligned, which every class size is.
#define POOL_HDR (((sizeof(mc_chunk) + 15u) / 16u) * 16u)

static mc_chunk *g_room[POOL_CLASSES];   // a static: internal SRAM on a board
static mc_chunk *g_chunks, *g_spare;
static mc_chunk *g_slabs, *g_slab_last;
static size_t    g_chunk_sz, g_chunk_usable;
static uintptr_t g_chunk_mask;
static size_t    g_pool_live, g_pool_cap;
static uint32_t  g_chunk_n;

// size -> class, or -1 for "not a pool size" (0, or over the ceiling).
// Arithmetic rather than a lookup table on purpose: this runs on every
// allocation and a const table on the S3 is a flash read.
static inline int pool_class(size_t n)
{
    if (n == 0 || n > POOL_MAX) return -1;
    if (n <= 64)  return (int)((n + 15) >> 4) - 1;   //  16  32  48  64
    if (n <= 128) return (int)((n + 31) >> 5) + 1;   //  96 128
    return (int)((n + 63) >> 6) + 3;                 // 192 256
}

// One block of `n` chunks of `sz` bytes, all idle, or NULL. sz is a power of
// two AND the alignment, because the free path recovers the chunk from a block
// with one AND. On the boards a slab is a block of the PSRAM ledger's PROCS row
// (moy_mem.h), an aligned TLSF block that trims both the leading gap and the
// tail back into the heap -- so the alignment costs a bigger search, not a
// bigger allocation. A slab of one chunk the heap refuses is growth nobody
// declared: with `post` its shortfall goes to the VM's task, which drops caches
// for it, and it is asked once more (THE SHORTFALL), on a service's own task as
// on the VM's.
static mc_chunk *slab_new(size_t sz, uint32_t n, int post)
{
    void *raw, *base;
    size_t bytes = sz * n;
#ifdef MOY_ON_BOARD
    uint32_t row = moy_mem_kind_row(MOY_MEM_PROCS);
    raw = moy_mem_try(row, bytes - MOYCORE_SLAB_WORD, sz, MOY_KMEM_PSRAM);
    if (raw == NULL && post && moy_mem_post(bytes, bytes + sz)) {   // (an aligned block is found
        raw = moy_mem_try(row, bytes - MOYCORE_SLAB_WORD, sz, MOY_KMEM_PSRAM);  // in one so much bigger)
    }
    if (raw == NULL) return NULL;
    base = raw;
#elif defined(__unix__) || defined(__APPLE__) || defined(__EMSCRIPTEN__)
    (void)post;
    if (posix_memalign(&raw, sz, bytes) != 0) return NULL;
    base = raw;
#else
    (void)post;
    raw = malloc(bytes + sz - 1);     // no aligned allocator: over-allocate,
    if (raw == NULL) return NULL;     // align by hand, and free the raw pointer
    base = (void *)(((uintptr_t)raw + sz - 1) & ~(uintptr_t)(sz - 1));
#endif
    mc_chunk *s = (mc_chunk *)base;
    for (uint32_t i = 0; i < n; i++) {
        ((mc_chunk *)((uint8_t *)base + i * sz))->slab = s;
    }
    s->raw = raw;
    s->idle = (uint16_t)((1u << n) - 1u);
    s->chunks = (uint16_t)n;
    s->snext = NULL;
    s->sprev = g_slab_last;
    if (g_slab_last != NULL) g_slab_last->snext = s;
    else                     g_slabs = s;
    g_slab_last = s;
    return s;
}

static void slab_free(mc_chunk *s)
{
    if (s->sprev != NULL) s->sprev->snext = s->snext;
    else                  g_slabs = s->snext;
    if (s->snext != NULL) s->snext->sprev = s->sprev;
    else                  g_slab_last = s->sprev;
#ifdef MOY_ON_BOARD
    (void)moy_mem_give(s->raw);
#else
    free(s->raw);
#endif
}

static uint32_t slab_all(const mc_chunk *s) { return (1u << s->chunks) - 1u; }

// A chunk of `sz` bytes: the oldest slab's that has one idle, else a new
// slab's, halved until the heap has room for it.
static mc_chunk *chunk_new(size_t sz)
{
    mc_chunk *s = g_slabs;
    while (s != NULL && s->idle == 0) s = s->snext;
    if (s == NULL) {
        uint32_t n = MOYCORE_SLAB_LEAST;
        while (n < MOYCORE_SLAB_MOST && n * 8u <= g_chunk_n) n *= 2u;
        for (; s == NULL && n > 0; n /= 2u) s = slab_new(sz, n, n == 1u);
        if (s == NULL) return NULL;
    }
    uint32_t i = 0;
    while (!(s->idle >> i & 1u)) i++;
    s->idle &= (uint16_t)~(1u << i);
    return (mc_chunk *)((uint8_t *)s + i * sz);
}

static void chunk_free(mc_chunk *c)
{
    mc_chunk *s = c->slab;
    s->idle |= (uint16_t)(1u << (((uintptr_t)c - (uintptr_t)s) / g_chunk_sz));
    if (s->idle == slab_all(s)) slab_free(s);
}

static inline void room_link(mc_chunk *c)
{
    c->rprev = NULL;
    c->rnext = g_room[c->cls];
    if (c->rnext != NULL) c->rnext->rprev = c;
    g_room[c->cls] = c;
    c->roomed = 1;
}

static inline void room_unlink(mc_chunk *c)
{
    if (c->rprev != NULL) c->rprev->rnext = c->rnext;
    else                  g_room[c->cls] = c->rnext;
    if (c->rnext != NULL) c->rnext->rprev = c->rprev;
    c->roomed = 0;
}

static void chunk_reset(mc_chunk *c, int cls)
{
    c->cls = (uint8_t)cls;
    c->freed = NULL;
    c->carve = (uint8_t *)c + POOL_HDR;
    c->carve_left = (uint32_t)g_chunk_usable;
    c->live = 0;
}

static mc_chunk *pool_add_chunk(int cls)
{
    mc_chunk *c = g_spare;
    if (c != NULL) {
        g_spare = NULL;              // already on the global list and counted
    } else {
        size_t want = g_chunk_sz;
        if (want == 0) {             // the first chunk of a run picks the size
            want = MOYCORE_POOL_CHUNK;
            for (;;) {
                c = chunk_new(want);
                if (c != NULL) break;
                if (want <= MOYCORE_POOL_CHUNK_MIN) return NULL;
                want >>= 1;
            }
            g_chunk_sz = want;
            g_chunk_mask = ~(uintptr_t)(want - 1);
            g_chunk_usable = want - POOL_HDR - 16u;
        } else {
            c = chunk_new(want);
            if (c == NULL) return NULL;
        }
        c->gprev = NULL;
        c->gnext = g_chunks;
        if (c->gnext != NULL) c->gnext->gprev = c;
        g_chunks = c;
        g_pool_cap += g_chunk_usable;
        g_chunk_n++;
    }
    chunk_reset(c, cls);
    room_link(c);
    return c;
}

// The last block of a chunk went back. Keep one empty chunk as the spare and
// give the rest to the heap -- pool_cap comes down with them, which is the
// number the burst-then-steady check watches.
static void pool_drop(mc_chunk *c)
{
    if (c->roomed) room_unlink(c);
    if (g_spare == NULL) {
        c->cls = POOL_CLASSES;       // classless until it is handed out again
        g_spare = c;
        return;
    }
    if (c->gprev != NULL) c->gprev->gnext = c->gnext;
    else                  g_chunks = c->gnext;
    if (c->gnext != NULL) c->gnext->gprev = c->gprev;
    g_pool_cap -= g_chunk_usable;
    g_chunk_n--;
    chunk_free(c);
}

static void *pool_alloc(int cls)
{
    mc_chunk *c = g_room[cls];       // by invariant: NULL, or it has room
    if (c == NULL) {
        c = pool_add_chunk(cls);
        if (c == NULL) return NULL;
    }
    size_t sz = POOL_SZ[cls];
    void *b = c->freed;
    if (b != NULL) {
        c->freed = *(void **)b;
    } else {
        b = c->carve;
        c->carve += sz;
        c->carve_left -= (uint32_t)sz;
    }
    c->live++;
    if (c->freed == NULL && c->carve_left < sz) room_unlink(c);
    g_pool_live += sz;
    return b;
}

static inline void pool_free(void *p, int cls)
{
    mc_chunk *c = (mc_chunk *)((uintptr_t)p & g_chunk_mask);
    *(void **)p = c->freed;
    c->freed = p;
    g_pool_live -= POOL_SZ[cls];
    if (--c->live == 0)   pool_drop(c);
    else if (!c->roomed)  room_link(c);
}

// Every chunk goes back at close, so nothing survives a run: the pool belongs
// to one lua_State and l_alloc serves no other caller, so by the time
// lua_close has returned, every block is back on a free list. mod_close is the
// only caller besides run_begin's own failure path.
static void pool_release(void)
{
    while (g_slabs != NULL) slab_free(g_slabs);
    g_chunks = NULL;
    g_spare = NULL;
    memset(g_room, 0, sizeof(g_room));
    g_chunk_n = 0;
    g_pool_live = 0;
    g_pool_cap = 0;
    g_chunk_sz = 0;
    g_chunk_usable = 0;
    g_chunk_mask = 0;
}

// The invariants the whole design rests on, checked from the outside, because
// the one that matters most -- a block masks back to its own chunk -- is
// invisible from Python and silent when it breaks: a wrong mask corrupts
// another chunk's header instead of faulting. 0 is clean; the codes are the
// order of the checks and are documented in README.md.
static int pool_check(void)
{
    size_t live = 0, seen = 0, idle = 0, held = 0;
    for (mc_chunk *c = g_chunks; c != NULL; c = c->gnext) {
        if (g_chunk_sz == 0) return -1;
        if (((uintptr_t)c & (uintptr_t)(g_chunk_sz - 1)) != 0) return -2;
        if (c->gnext != NULL && c->gnext->gprev != c) return -3;
        if (c->cls > POOL_CLASSES) return -4;
        seen++;
        size_t at = ((uintptr_t)c - (uintptr_t)c->slab) / g_chunk_sz;
        if (at >= c->slab->chunks || (c->slab->idle >> at & 1u)) return -16;
        if (c == g_spare) {
            if (c->live != 0 || c->roomed) return -5;
            continue;
        }
        if (c->cls >= POOL_CLASSES) return -4;
        size_t sz = POOL_SZ[c->cls];
        size_t carved = (g_chunk_usable - c->carve_left) / sz;
        size_t freed = 0;
        for (void *b = c->freed; b != NULL; b = *(void **)b) {
            if ((mc_chunk *)((uintptr_t)b & g_chunk_mask) != c) return -6;
            if (((uintptr_t)b - ((uintptr_t)c + POOL_HDR)) % sz != 0) return -7;
            if (++freed > carved) return -8;      // a cycle, or a double free
        }
        if (c->live + freed != carved) return -9;
        // Room is not an opinion: a chunk is on its class's list exactly when
        // it can serve the next allocation without a new chunk.
        if (c->roomed != (c->freed != NULL || c->carve_left >= sz)) return -10;
        live += c->live * sz;
    }
    if (g_spare != NULL && g_spare->cls != POOL_CLASSES) return -11;
    if (seen != g_chunk_n) return -12;
    if (g_pool_cap != (size_t)g_chunk_n * g_chunk_usable) return -13;
    for (mc_chunk *s = g_slabs; s != NULL; s = s->snext) {
        if (s->idle == slab_all(s)) return -17;     // a slab nobody uses is the heap's
        held += s->chunks;
        for (uint32_t i = 0; i < s->chunks; i++) idle += s->idle >> i & 1u;
    }
    if (held != seen + idle) return -18;
    if (live != g_pool_live) return -14;
    for (int cls = 0; cls < POOL_CLASSES; cls++)
        for (mc_chunk *c = g_room[cls]; c != NULL; c = c->rnext)
            if (c->cls != cls || !c->roomed) return -15;
    return 0;
}
#endif  // MOYCORE_POOL

// The VM's allocator. Small requests come off the pool, everything else off
// the heap, and a block that crosses the ceiling in either direction is copied
// -- Lua's contract gives the true old size, so both ends of the move know
// exactly how many bytes are live.
static void *l_alloc(void *ud, void *ptr, size_t osize, size_t nsize)
{
    (void)ud;
    if (ptr == NULL) osize = 0;      // lua_Alloc contract: a type tag, not a size
#if MOYCORE_POOL
    int oc = (ptr != NULL) ? pool_class(osize) : -1;
    int nc = pool_class(nsize);      // nsize == 0 -> -1, which is the free path
    if (oc >= 0 && nc >= 0) {
        if (oc == nc) {              // grow or shrink inside one class
            census_sub(ptr, osize);  // the BLOCK does not move; the bytes Lua
            census_add(ptr, nsize);  // asked for did, and the free subtracts
            return ptr;              // the new number, so re-charge it here
        }
        void *np = pool_alloc(nc);
        if (np == NULL) return NULL;
        memcpy(np, ptr, nsize < osize ? nsize : osize);
        pool_free(ptr, oc);
        census_sub(ptr, osize);
        census_add(np, nsize);
        return np;
    }
    if (oc >= 0) {                   // leaving the pool: freed, or grown past 256
        if (nsize == 0) {
            pool_free(ptr, oc);
            census_sub(ptr, osize);
            return NULL;
        }
        void *np = big_realloc(NULL, 0, nsize);
        if (np == NULL) return NULL;
        memcpy(np, ptr, osize);
        pool_free(ptr, oc);
        census_sub(ptr, osize);
        return np;
    }
    if (nc >= 0) {                   // entering it: fresh, or shrunk into range
        void *np = pool_alloc(nc);
        if (np == NULL) return NULL;
        census_add(np, nsize);
        if (ptr != NULL) {
            memcpy(np, ptr, nsize);
            big_realloc(ptr, osize, 0);
        }
        return np;
    }
#endif
    return big_realloc(ptr, osize, nsize);
}

// -- the p8 shim's masked map walk (#66 M0) ----------------------------------
//
// Carried over from moy_lua, which is the point: without it a ported p8 cart
// runs its map through the shim's LUA cell loop -- 4.5ms of celeste's S3
// render, measured by difference -- and moving the cart to moycore would have
// silently handed that back. "One runtime" has to mean the fast one.
//
// Simpler here than in moy_lua by exactly the amount moycore is worth: there,
// each surviving cell had to be appended as a quad through the batch protocol
// so blit_batch's walk drew it; here the raster IS libmoy and a cell is a call
// to the same moy_spr the cart's own spr() reaches. No new raster either way.
//
// Deliberately NOT named `map`: the console's map() keeps its Python lane (it
// owns the Fold-2 cache). These are shim machinery with p8 semantics -- tile 0
// never draws, colorkey 0, scale 1, no flip -- and the __gff__ flag byte gates
// each cell against the mask. The shim nil-guards both and keeps its Lua loop,
// which is what a build without them still takes.

// MOY_FLAGS wide: libmoy's own fget/fset/map(..., layers) read the console's
// flag table (SPEC.md 3.5), and this is that table here.

// The PICO-8 machine (libmoy moy_p8.c): 64KB of memory and a ROM snapshot,
// reseeded per run by moy_p8_open. The buffers are the caller's, handed over
// by moycore_lua_p8_memory (modmoycore.c's p8_memory hands Python's), like
// the framebuffer, the sheet and the map -- NOT taken from the ESP heap. The S3 boards' MicroPython heap owns
// all but ~1.5KB of the PSRAM region, so an 81KB heap_caps_malloc there takes
// the last of Lua's own PSRAM fallback and every Lua cart dies with "not
// enough memory" -- seen on both S3 boards.
// See moy-spec proposals/p8-memory-map.md for what a byte costs.
#define g_p8 (RUN.p8)
#define g_p8mem (RUN.p8mem)
#define g_p8rom (RUN.p8rom)
static uint8_t *g_p8_next_mem, *g_p8_next_rom;   // the next open's, the row's from then

// __moy_map_flags(hex): the baked __gff__ table, two hex chars per sprite,
// crossed ONCE at shim boot. A bad nibble reads as 0, exactly like the shim's
// own tonumber(..., 16). Non-string clears.
static int l_map_flags(lua_State *L)
{
    size_t len = 0, n, i;
    const char *s;
    memset(RUN.c.flags, 0, sizeof(RUN.c.flags));
    s = (lua_type(L, 1) == LUA_TSTRING) ? lua_tolstring(L, 1, &len) : NULL;
    if (s == NULL) { lua_pushboolean(L, 0); return 1; }
    n = len / 2;
    if (n > sizeof(RUN.c.flags)) n = sizeof(RUN.c.flags);
    for (i = 0; i < n; i++) {
        int hi = moy_hex_value((unsigned char)s[2 * i]);
        int lo = moy_hex_value((unsigned char)s[2 * i + 1]);
        if (hi >= 0 && lo >= 0) RUN.c.flags[i] = (uint8_t)((hi << 4) | lo);
    }
    lua_pushboolean(L, 1);
    return 1;
}

// __moy_map_masked(celx, cely, sx, sy, cw, ch, mask) -> bool: true when the
// walk ran (even if every cell was masked out); false when the caller must
// take its Lua-loop fallback (no sheet/map, odd args). Map cells store tile
// id + 1 (0 = empty), so a cell draws when its id > 0 and, under a nonzero
// mask, when (gff[id] & mask) != 0 -- the shim's exact condition.
static int l_map_masked(lua_State *L)
{
    int v[7], i, cx, cy;
    int celx, cely, sx, sy, cw, ch, mask, mw, mh;
    const uint8_t *cells;
    if (!RUN.c.con.sheet || !RUN.c.con.map || lua_gettop(L) != 7) {
        lua_pushboolean(L, 0);
        return 1;
    }
    for (i = 0; i < 7; i++) {
        if (!lua_isnumber(L, i + 1)) { lua_pushboolean(L, 0); return 1; }
        v[i] = (int)lua_tointeger(L, i + 1);
    }
    celx = v[0]; cely = v[1]; sx = v[2]; sy = v[3];
    cw = v[4]; ch = v[5]; mask = v[6];
    cells = RUN.c.con.map->cells;
    mw = RUN.c.con.map->w;
    mh = RUN.c.con.map->h;
    for (cy = 0; cy < ch; cy++) {
        int my = cely + cy;
        const uint8_t *row;
        int py = sy + cy * 8;
        if (my < 0 || my >= mh) continue;     // off-map rows read empty
        row = cells + (size_t)my * (size_t)mw;
        for (cx = 0; cx < cw; cx++) {
            int mx = celx + cx, id;
            if (mx < 0 || mx >= mw) continue;
            id = (int)row[mx] - 1;
            if (id <= 0) continue;            // empty, or p8's never-drawn 0
            if (mask != 0 && (RUN.c.flags[id] & mask) == 0) continue;
            moy_spr(RUN.c.con.canvas, RUN.c.con.sheet, id,
                    sx + cx * 8, py, 0, 1, 0);
        }
    }
    lua_pushboolean(L, 1);
    return 1;
}

// lua_gc_mode(mode [, a [, b [, c]]]) -> (heap_kb, running, generational), or
// None with no run. ARMS: the mode is re-applied at the next load(), because
// every A/B tool here relaunches the cart to change one thing.
//
// WHY THIS IS A KNOB AT ALL. moss moss holds a ONE MEGABYTE Lua heap --
// moycore.gc() right after the cart starts, against 151KB for dungeons &
// diagrams through the same importer and 75KB for a hand-written Lua cart --
// so the emitted shim is ~60-75KB of it and the rest is the cart's own data,
// out of 141 lines of PICO-8 source. A collector walking a megabyte every few
// frames is frame time, and unlike the shim and unlike libmoy it is NOT
// vendored: the VM is opened in this file, so its collector is ours to tune.
//
// It is also the one cost the sampling profiler above can UNDER-report, which
// is why they shipped together. Collection runs inside the allocator at a
// checkGC point rather than as counted VM instructions, so it generates no
// samples of its own: it lands in `cyc` -- the wall clock between samples,
// charged to whichever function tripped it -- and never in `smp`. A function
// whose cyc share far exceeds its smp share is ALLOCATING, not computing, and
// that gap is the collector. Reading smp alone would call it the cart's code.
//
//   mode -1  read only          0  stop             1  restart
//        2   incremental(pause, stepmul, stepsize)
//        3   generational(minormul, majormul)
//
// A parameter of -1 leaves that one alone (Lua spells that 0; -1 is used here
// so a caller can pass 0 for "the engine default" without meaning "keep").
static int g_gc_mode = -1;                 // armed request, -1 = leave alone
static int g_gc_a = -1, g_gc_b = -1, g_gc_c = -1;
#define g_gc_gen (RUN.gc_gen)              // the live mode, tracked: asking
                                           // Lua costs a mode change

#define MOYCORE_APP_GC_MAJOR 50            // per cent an app's heap grows by before
                                           // a major collection

static void lua_gc_apply(lua_State *L, int mode, int a, int b, int c)
{
    switch (mode) {
    case 0: lua_gc(L, LUA_GCSTOP); break;
    case 1: lua_gc(L, LUA_GCRESTART); break;
    case 2:
        lua_gc(L, LUA_GCINC, a < 0 ? 0 : a, b < 0 ? 0 : b, c < 0 ? 0 : c);
        lua_gc(L, LUA_GCRESTART);
        g_gc_gen = 0;
        break;
    case 3:
        lua_gc(L, LUA_GCGEN, a < 0 ? 0 : a, b < 0 ? 0 : b);
        lua_gc(L, LUA_GCRESTART);
        g_gc_gen = 1;
        break;
    default: break;
    }
}

void moycore_lua_gc_arm(int mode, int a, int b, int c)
{
    g_gc_mode = mode;
    g_gc_a = a; g_gc_b = b; g_gc_c = c;
    if (RUN.L) lua_gc_apply(RUN.L, mode, a, b, c);
}

int moycore_lua_settle(moycore_run *r)
{
    lua_gc(r->L, LUA_GCCOLLECT);
    r->gc_left = (uint32_t)lua_gc(r->L, LUA_GCCOUNT);
    return (int)r->gc_left;
}

int moycore_lua_gc_generational(void)
{
    return g_gc_gen;
}

void moycore_lua_p8_memory(uint8_t *mem, uint8_t *rom)
{
    g_p8_next_mem = mem;
    g_p8_next_rom = rom;
}

void moycore_lua_p8_sheet(moycore_run *r)
{
    const uint8_t *px;
    uint32_t a;
    if (r == NULL || r->p8mem == NULL || r->c.con.sheet == NULL) return;
    px = r->c.con.sheet->pix;
    for (a = 0; a < 0x2000; a++) {
        uint8_t v = (uint8_t)((px[a * 2] & 15) | ((px[a * 2 + 1] & 15) << 4));
        r->p8mem[a] = v;
        if (r->p8rom) r->p8rom[a] = v;
    }
}

// -- the meters ----------------------------------------------------------------

void moycore_lua_meters(moycore_lua_meters_t *out)
{
    out->sram_live = g_live_r[0];
    out->psram_live = g_live_r[1];
    out->peak = g_peak;
    out->sram_denied = g_sram_denied;
#if MOYCORE_POOL
    out->pool_live = g_pool_live;
    out->pool_cap = g_pool_cap;
    out->pool_chunks = g_chunk_n;
#else
    out->pool_live = out->pool_cap = 0;
    out->pool_chunks = 0;
#endif
    out->sram_free_min = g_sram_free_min;
    out->psram_fallback = g_psram_fallback;
    out->sram_floor = g_sram_floor;
}

void moycore_lua_meters_reset(void)
{
    g_sram_free_min = SIZE_MAX;
    g_psram_fallback = 0;
}

size_t moycore_lua_set_sram_floor(size_t bytes)
{
#ifdef MOY_ON_BOARD
    if (bytes < 16 * 1024) bytes = 16 * 1024;
    if (bytes > 256 * 1024) bytes = 256 * 1024;
    g_sram_floor = bytes;
    return bytes;
#else
    (void)bytes;
    return MOYCORE_SRAM_FLOOR;
#endif
}

size_t moycore_lua_sram_cap_next(size_t bytes)
{
    g_sram_cap_next = bytes;
    return bytes != SIZE_MAX ? bytes : MOYCORE_SRAM_CAP;
}

int moycore_lua_two_regions(void)
{
#ifdef MOY_ON_BOARD
    return 1;
#else
    return g_sram_sim != 0;
#endif
}

size_t moycore_lua_sram_sim(size_t bytes)
{
#ifdef MOY_ON_BOARD
    (void)bytes;
    return 0;
#else
    g_sram_sim = bytes;
    return g_sram_sim;
#endif
}

int moycore_lua_pool_check(void)
{
#if MOYCORE_POOL
    return pool_check();
#else
    return 0;
#endif
}

// -- the run -------------------------------------------------------------------

static void put_err(char *err, size_t n, const char *msg)
{
    if (err != NULL && n > 0) {
        snprintf(err, n, "%s", msg != NULL ? msg : "load failed");
    }
}


// -- the cart's layers, paint images and scenes, in C (native/moy_play/moy_play.h) --
//
// __layer_new and __image_handle, which the handles prelude
// (runtime/run/lua_ext.py's prelude_handles()) captures, and the scene natives
// (moycore_scene.h): a layer's pixels and a paint image's indices are the
// run's, so none of them crosses into Python.
//
// THE RUN OWNS THEM. The kernel's Player mints an OWNER row for the run at its
// launch (moycore_lua_owner), and every pixel buffer here is a BUF row on loan
// to it (native/moy_glass/moy_buf.h): counted as cart memory, and returned
// with the run if anything outlives the close. Without an owner (a run the
// Player did not launch, an image with no glass) the buffers are plain
// allocations, PSRAM on a board. A paint image is an IMAGE row
// (native/moy_spine/moy_htab.h), and its handle is the cart's `__img`: the
// row holds the .moyimg text, handed over before the load
// (moycore_lua_image_put), or for an image of the cart's images.moypak where
// its text is in that file (moycore_lua_image_put_at), and the indices,
// decoded at its first image(name). A run holds at most 256 of them (§9 decision 5): past that,
// image() fails loudly. Every table here lives in PSRAM on a board, freed by
// moycore_lua_close after the VM.
//
// THE INDICES ARE A CACHE. A row keeps its text for the run, or where it is
// in the file, so its indices can always be made again (a packed image's
// text is read into a buffer for the decode and let go after it): a decode that would take the run's decoded bytes
// past the cache's budget first drops the least recently drawn images that
// no draw of this tick or the last one used, and a dropped image is decoded
// again at its next draw (image_pixels). A frame's own images are never
// dropped for the budget, so a frame that draws more than it holds goes over
// it rather than decoding every frame; only an allocation that fails drops
// them too, oldest first, before the decode gives up. Every image here was
// loaded: the pixels a cart builds are its layers', never dropped. Nothing
// keeps a pointer to the indices past one draw.
//
// The budget is an eighth of the board's PSRAM (of its internal heap on a
// board without), so 1 MB on an S3's 8 MB and 4 MB on a P4's 32 MB, and
// 32 MB on a host; MOYCORE_IMAGE_CACHE, in bytes, fixes it.
static size_t image_budget(void)
{
#if defined(MOYCORE_IMAGE_CACHE)
    return MOYCORE_IMAGE_CACHE;
#elif defined(MOY_ON_BOARD) && MOY_HAS_PSRAM
    return heap_caps_get_total_size(MALLOC_CAP_SPIRAM) / 8u;
#elif defined(MOY_ON_BOARD)
    return heap_caps_get_total_size(MALLOC_CAP_8BIT) / 8u;
#else
    return (size_t)32 << 20;
#endif
}

typedef struct {
    char    *name;               // NUL-terminated
    char    *text;               // the .moyimg, `n` bytes; NULL: in the pack at `at`
    size_t   n;
    uint32_t at;
    uint8_t *pix;                // w*h indices once decoded; NULL before
    uint32_t buf;                // pix's BUF row, 0 when it is a plain allocation
    uint32_t w, h;
    uint32_t cap;                // pix's bytes, w*h + 1
    uint32_t used;               // the tick that last drew it (moycore_run_ticks)
    int      bad;                // decoded once and found not a picture
} mc_image_t;

typedef struct {
    moy_pixel *pix;
    uint32_t buf;
    int w, h;
} mc_layer_t;

// The run's own, in its row (moycore_lua.h).
#define g_imgs (*(moy_htab_t **)&RUN.imgs)       // IMAGE rows of mc_image_t
#define g_lay (*(mc_layer_t **)&RUN.lay)
#define g_nlay (RUN.nlay)
#define g_caplay (RUN.caplay)
#define g_scenes (*(moycore_scenes_t **)&RUN.scenes)   // the .moyscene texts
#define g_owner (RUN.owner)                    // the run's OWNER row, or 0

static size_t g_img_cache;                    // 0: image_budget() at the first decode

static void *media_alloc(size_t n)
{
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
}

static void media_free(void *p)
{
    moy_kfree(p);
}

static void tab_release(void *p, size_t n)
{
    (void)n;
    media_free(p);
}

static const moy_htab_mem_t g_tab_mem = { media_alloc, tab_release };

// -- the rows (moycore_lua.h's THE RUNS ARE ROWS) ------------------------------

moycore_run *moycore_run_row;
static moycore_run *g_rows[MOYCORE_RUNS];
static moycore_run *g_idle;            // current while no run is: PSRAM, kept
static uint16_t g_row_gen;
// The next run's OWNER: the Player's launch comes before the runtime makes
// the run's row, which takes it.
static uint32_t g_owner_next;

// A run's row: internal SRAM first, where every verb's console reads are
// (a compiled cart's draw state measured a frame's worth slower from PSRAM
// on the S3s), held only while its run is, so the idle desk pays nothing.
static void *row_alloc(void)
{
    void *p = moy_kalloc(sizeof(moycore_run), MOY_LIFE_RUN, MOY_KMEM_INTERNAL | MOY_KMEM_ZERO);
    if (p) return p;
    return media_alloc(sizeof(moycore_run));
}

// The code area's (moy_code_uses.h), where the image has one.
#pragma weak moy_code_uses_end

static moycore_run *row_make(int slot)
{
    moycore_run *r = g_rows[slot];
    if (r == NULL) {
        r = (moycore_run *)row_alloc();
        if (r == NULL) return NULL;
        g_rows[slot] = r;
    } else if (r->code.n != 0u && moy_code_uses_end != NULL) {
        moy_code_uses_end(&r->code);    // a run that ended before its VM opened
    }
    memset(r, 0, sizeof(*r));
    r->slot = (uint8_t)slot;
    g_row_gen = (uint16_t)(g_row_gen >= 0x7fffu ? 1u : g_row_gen + 1u);
    r->gen = g_row_gen;
    r->owner = g_owner_next;
    g_owner_next = 0;
    r->sram_cap = g_sram_cap_next != SIZE_MAX ? g_sram_cap_next : MOYCORE_SRAM_CAP;
    g_sram_cap_next = SIZE_MAX;
    r->proc = moy_proc_take();
    return r;
}

static int row_held(const moycore_run *r)
{
    return r != NULL && (r->open || r->L != NULL || r->wasm);
}

moycore_run *moycore_run_first(void)
{
    if (g_idle == NULL) {
        g_idle = (moycore_run *)media_alloc(sizeof(moycore_run));
        if (g_idle == NULL) {
            // No memory for even the idle row: nothing can run, and every
            // caller reads a zero row in flash rather than a NULL one (a
            // write to it faults; only a made row is written).
            static const moycore_run none;
            return (moycore_run *)&none;
        }
    }
    moycore_run_row = g_idle;
    return moycore_run_row;
}

moycore_run *moycore_run_new(void)
{
    for (int i = 0; i < MOYCORE_RUNS; i++) {
        if (row_held(g_rows[i])) continue;
        moycore_run *r = row_make(i);
        if (r == NULL) return NULL;
        moycore_run_use(r);
        return r;
    }
    return NULL;
}

void moycore_run_use(moycore_run *r)
{
    if (r == NULL) return;
    moycore_run_row = r;
    moycore_run_cur = r->open ? &r->c : NULL;
}

moycore_run *moycore_run_at(int slot)
{
    return slot >= 0 && slot < MOYCORE_RUNS ? g_rows[slot] : NULL;
}

uint32_t moycore_run_handle(const moycore_run *r)
{
    return r != NULL ? (uint32_t)r->gen << 3 | r->slot : 0u;
}

moycore_run *moycore_run_of(uint32_t h)
{
    moycore_run *r = moycore_run_at((int)(h & 7u));
    return r != NULL && h != 0u && r->gen == (h >> 3) && row_held(r) ? r : NULL;
}

int moycore_run_count(void)
{
    int n = 0;
    for (int i = 0; i < MOYCORE_RUNS; i++) n += row_held(g_rows[i]);
    return n;
}

void moycore_run_end(moycore_run *r)
{
    if (r == NULL || r->slot >= MOYCORE_RUNS || g_rows[r->slot] != r) return;
    g_rows[r->slot] = NULL;
    if (moycore_run_row == r) {
        moycore_run_row = NULL;         // the idle row, at the next ask
        moycore_run_cur = NULL;
    }
    media_free(r);
}

size_t moycore_run_heap(const moycore_run *r)
{
    if (r == NULL || r->L == NULL) return 0;
    return (size_t)lua_gc(r->L, LUA_GCCOUNT, 0) * 1024u + (size_t)lua_gc(r->L, LUA_GCCOUNTB, 0);
}

// Whether any row still has a VM: the pool's chunks are every state's.
static int any_vm(void)
{
    for (int i = 0; i < MOYCORE_RUNS; i++)
        if (g_rows[i] != NULL && g_rows[i]->L != NULL) return 1;
    return 0;
}

void moycore_lua_owner(uint32_t owner)
{
    g_owner_next = owner;
}

void moycore_lua_owner_ends(uint32_t owner)
{
    if (owner == 0u) return;
    for (int i = 0; i < MOYCORE_RUNS; i++)
        if (g_rows[i] != NULL && g_rows[i]->owner == owner)
            moycore_layers_forget(&g_rows[i]->layers);
}

// `n` zeroed pixel bytes for the run: a BUF row on loan to its owner, or a
// plain allocation (`*buf` 0) without one or when the glass refuses.
static void *px_alloc(size_t n, uint8_t role, uint32_t *buf)
{
    *buf = 0;
    if (g_owner != 0u && moy_glass_ready()) {
        uint32_t h;
        moy_buf_row_t *r;
        if (moy_buf_new(&h, n, role, g_owner) == MOY_GLASS_OK
            && moy_buf_get(h, &r) == MOY_GLASS_OK && r->px != NULL) {
            memset(r->px, 0, n);       // a pooled row holds its last pixels
            *buf = h;
            return r->px;
        }
    }
    return media_alloc(n);              // no owner, a dead one, or the glass refused
}

static void px_free(void *p, uint32_t buf)
{
    if (buf != 0u) {
        moy_buf_release(buf);          // STALE once the owner ended: nothing left
    } else {
        media_free(p);
    }
}

int moycore_lua_image_put(const char *name, const char *text, size_t n)
{
    size_t nn = strlen(name);
    uint32_t h;
    void *row;
    mc_image_t *im;
    if (g_imgs == NULL) {
        g_imgs = moy_htab_new(&g_tab_mem, MOY_KIND_IMAGE, MOY_HTAB_SLOTS, sizeof(mc_image_t));
        if (g_imgs == NULL) return -1;
    }
    if (moy_htab_add(g_imgs, &h, &row) != MOY_HTAB_OK) return -1;
    im = (mc_image_t *)row;
    im->name = (char *)media_alloc(nn + 1);
    im->text = (char *)media_alloc(n ? n : 1);
    if (!im->name || !im->text) {
        media_free(im->name);
        media_free(im->text);
        moy_htab_release(g_imgs, h);
        return -1;
    }
    memcpy(im->name, name, nn + 1);
    memcpy(im->text, text, n);
    im->n = n;
    return 0;
}

int moycore_lua_image_put_at(const char *name, const char *dir, uint32_t at, size_t n)
{
    size_t nn = strlen(name);
    uint32_t h;
    void *row;
    mc_image_t *im;
    if (RUN.pack == NULL && (RUN.pack = moycore_files_open(dir, NULL, 0)) == NULL) return -1;
    if (g_imgs == NULL) {
        g_imgs = moy_htab_new(&g_tab_mem, MOY_KIND_IMAGE, MOY_HTAB_SLOTS, sizeof(mc_image_t));
        if (g_imgs == NULL) return -1;
    }
    if (moy_htab_add(g_imgs, &h, &row) != MOY_HTAB_OK) return -1;
    im = (mc_image_t *)row;
    if ((im->name = (char *)media_alloc(nn + 1)) == NULL) {
        moy_htab_release(g_imgs, h);
        return -1;
    }
    memcpy(im->name, name, nn + 1);
    im->n = n;
    im->at = at;
    return 0;
}

int moycore_lua_scene_put(const char *name, const char *text, size_t n)
{
    // A Lua run's table is made at its state's open (media_open); a compiled
    // run, which has no state, makes it at its first scene.
    if (g_scenes == NULL) g_scenes = (moycore_scenes_t *)media_alloc(sizeof(*g_scenes));
    if (g_scenes == NULL) return -1;
    return moycore_scenes_put(g_scenes, name, text, n, media_alloc, media_free);
}

static void media_release(void)
{
    if (g_scenes != NULL) {
        moycore_scenes_release(g_scenes, media_free);
        media_free(g_scenes);
        g_scenes = NULL;
    }
    if (g_imgs != NULL) {
        for (uint32_t s = 0; s < moy_htab_slots(g_imgs); s++) {
            if (!moy_htab_live(g_imgs, s)) continue;
            mc_image_t *im = (mc_image_t *)moy_htab_row(g_imgs, s);
            media_free(im->name);
            media_free(im->text);
            px_free(im->pix, im->buf);
        }
        moy_htab_free(g_imgs);
        g_imgs = NULL;
    }
    moycore_files_close(RUN.pack);
    RUN.pack = NULL;
    RUN.img_held = 0;
    for (int i = 0; i < g_nlay; i++) px_free(g_lay[i].pix, g_lay[i].buf);
    media_free(g_lay);
    g_lay = NULL;
    g_nlay = g_caplay = 0;
}

static mc_image_t *image_row(lua_Integer h)
{
    void *row;
    if (g_imgs == NULL || h <= 0 || h > 0x3fffffff
        || moy_htab_get(g_imgs, (uint32_t)h, &row) != MOY_HTAB_OK)
        return NULL;
    return (mc_image_t *)row;
}

static void image_drop(mc_image_t *im)
{
    px_free(im->pix, im->buf);
    RUN.img_held -= im->cap;
    im->pix = NULL;
    im->buf = 0;
}

// The least recently drawn image holding its indices, but `keep`, last drawn
// before tick `before`; NULL for none.
static mc_image_t *image_oldest(const mc_image_t *keep, uint32_t before)
{
    mc_image_t *o = NULL;
    for (uint32_t s = 0; s < moy_htab_slots(g_imgs); s++) {
        mc_image_t *im;
        if (!moy_htab_live(g_imgs, s)) continue;
        im = (mc_image_t *)moy_htab_row(g_imgs, s);
        if (im == keep || !im->pix || (int32_t)(im->used - before) >= 0) continue;
        if (o == NULL || (int32_t)(im->used - o->used) < 0) o = im;
    }
    return o;
}

// The image's indices, decoded when it holds none (THE INDICES ARE A CACHE),
// and stamped drawn this tick; NULL with `bad` set for not a picture, NULL
// without it for no memory to decode it.
static const uint8_t *image_pixels(mc_image_t *im)
{
    uint32_t now = moycore_run_ticks();
    if (!im->pix && !im->bad) {
        uint32_t w = 0, h = 0;
        size_t cap;
        void *work;
        mc_image_t *o;
        const char *text = im->text;
        char *read = NULL;
        if (text == NULL) {                // packed: its bytes, for this decode
            static const char pack[] = "images.moypak";
            if ((read = (char *)media_alloc(im->n ? im->n : 1)) == NULL) return NULL;
            if (moycore_files_read(RUN.pack, pack, sizeof(pack) - 1, im->at, (uint8_t *)read,
                                   (uint32_t)im->n) != (int32_t)im->n) {
                media_free(read);
                im->bad = 1;
                return NULL;
            }
            text = read;
        }
        if (moy_img_head(text, im->n, &w, &h) != MOY_IMG_OK
            || (size_t)w * (size_t)h >= ((size_t)1 << 26)) {
            media_free(read);
            im->bad = 1;
            return NULL;
        }
        cap = (size_t)w * (size_t)h + 1;
        if (g_img_cache == 0) g_img_cache = image_budget();
        while (RUN.img_held + cap > g_img_cache && (o = image_oldest(im, now - 1u)) != NULL)
            image_drop(o);
        for (;;) {
            im->pix = (uint8_t *)px_alloc(cap, MOY_ROLE_BAKE, &im->buf);
            work = im->pix ? media_alloc(moy_img_work_size()) : NULL;
            if (work) break;
            px_free(im->pix, im->buf);
            im->pix = NULL;
            im->buf = 0;
            if ((o = image_oldest(im, now + 1u)) == NULL) {
                media_free(read);
                return NULL;
            }
            image_drop(o);
        }
        if (moy_img_decode(text, im->n, im->pix, cap, &im->w, &im->h, work) != MOY_IMG_OK) {
            px_free(im->pix, im->buf);
            im->pix = NULL;
            im->buf = 0;
            im->bad = 1;
        } else {
            im->cap = (uint32_t)cap;
            RUN.img_held += cap;
        }
        media_free(work);
        media_free(read);
    }
    if (im->pix) im->used = now;
    return im->pix;
}

int32_t moycore_image_find(const char *name, size_t n)
{
    for (uint32_t s = 0; g_imgs != NULL && s < moy_htab_slots(g_imgs); s++) {
        if (!moy_htab_live(g_imgs, s)) continue;
        mc_image_t *im = (mc_image_t *)moy_htab_row(g_imgs, s);
        if (strlen(im->name) != n || memcmp(im->name, name, n) != 0) continue;
        if (image_pixels(im)) return (int32_t)moy_htab_handle(g_imgs, s);
        return im->bad ? 0 : -1;
    }
    return 0;
}

const uint8_t *moycore_image_pix(int32_t h, uint32_t *w, uint32_t *ht)
{
    mc_image_t *im = image_row(h);
    if (im == NULL || !image_pixels(im)) return NULL;
    *w = im->w;
    *ht = im->h;
    return im->pix;
}

size_t moycore_lua_image_cache(size_t bytes)
{
    if (bytes) g_img_cache = bytes;
    if (g_img_cache == 0) g_img_cache = image_budget();
    return g_img_cache;
}

size_t moycore_lua_image_held(void)
{
    return RUN.img_held;
}

// __image_handle(name) -> the image's IMAGE handle, or -1: no such image, or
// not a picture.
static int l_image_handle(lua_State *L)
{
    size_t n;
    const char *name = luaL_checklstring(L, 1, &n);
    int32_t h = moycore_image_find(name, n);
    if (h < 0) return luaL_error(L, "image: out of memory for \"%s\"", name);
    lua_pushinteger(L, h > 0 ? (lua_Integer)h : -1);
    return 1;
}

// -- a compiled cart's scenes (moycore_lua.h) ---------------------------------

// Scene `name`'s index (NULL: the active one), or -1.
static int scene_at(const char *name, size_t n)
{
    const moycore_scenes_t *s = g_scenes;
    if (s == NULL || s->n == 0) return -1;
    if (name == NULL) return s->active < s->n ? s->active : 0;
    for (int i = 0; i < s->n; i++)
        if (strlen(s->name[i]) == n && memcmp(s->name[i], name, n) == 0) return i;
    return -1;
}

// Scene `i`'s rows, as Scenes._parse reads them: each object of the list it
// is, in order, to fn(ctx, k, row) until it answers non-zero. The rows seen.
static int32_t scene_walk(int i, moycore_scene_row_fn fn, void *ctx)
{
    const char *t = g_scenes->text[i], *end = t + g_scenes->len[i];
    const char *v = moy_json_ws(t, end), *ve, *k, *ke, *e, *ee;
    moy_json_iter_t it;
    int32_t n = 0;
    ve = moy_json_value(v, end, 0);
    if (!ve || moy_json_ws(ve, end) != end || moy_json_kind(v, ve) != MOY_JSON_ARR) return 0;
    moy_json_iter(&it, v, ve);
    while (moy_json_next(&it, &k, &ke, &e, &ee)) {
        if (moy_json_kind(e, ee) != MOY_JSON_OBJ) continue;
        if (fn != NULL && fn(ctx, n, e, ee)) return n + 1;
        n++;
    }
    return n;
}

static void put_i32(uint8_t *p, int32_t v)
{
    uint32_t u = (uint32_t)v;
    p[0] = (uint8_t)u;
    p[1] = (uint8_t)(u >> 8);
    p[2] = (uint8_t)(u >> 16);
    p[3] = (uint8_t)(u >> 24);
}

typedef struct {
    uint8_t *out;
    uint32_t cap;
} rows_t;

void moycore_scene_record(const char *o, const char *oe, uint8_t *p)
{
    const char *v, *ve, *tag = "";
    size_t tn = 0;
    put_i32(p, (int32_t)mcs_int_field(o, oe, "tile"));
    put_i32(p + 4, (int32_t)mcs_int_field(o, oe, "x"));
    put_i32(p + 8, (int32_t)mcs_int_field(o, oe, "y"));
    put_i32(p + 12, (int32_t)mcs_int_field(o, oe, "flip"));
    memset(p + 16, 0, MOYCORE_ACTOR_TAG);
    if (moy_json_get(o, oe, "tag", &v, &ve)) {
        switch (moy_json_kind(v, ve)) {
        case MOY_JSON_STR:
            moy_json_strcut(v, ve, (char *)p + 16, MOYCORE_ACTOR_TAG - 1);
            return;
        case MOY_JSON_TRUE: tag = "True"; break;
        case MOY_JSON_FALSE: tag = "False"; break;
        case MOY_JSON_NULL: tag = "None"; break;
        default:
            tag = v;
            tn = (size_t)(ve - v);
            break;
        }
    }
    if (tn == 0) tn = strlen(tag);
    memcpy(p + 16, tag, tn < MOYCORE_ACTOR_TAG - 1 ? tn : MOYCORE_ACTOR_TAG - 1);
}

static int row_record(void *ctx, int32_t k, const char *o, const char *oe)
{
    rows_t *r = (rows_t *)ctx;
    if ((uint32_t)(k + 1) * MOYCORE_ACTOR <= r->cap)
        moycore_scene_record(o, oe, r->out + (size_t)k * MOYCORE_ACTOR);
    return 0;
}

int32_t moycore_scene_each(const char *name, size_t n, moycore_scene_row_fn fn, void *ctx)
{
    int i = scene_at(name, n);
    return i < 0 ? -1 : scene_walk(i, fn, ctx);
}

int32_t moycore_scene_rows(const char *name, size_t n, uint8_t *out, uint32_t cap)
{
    int i = scene_at(name, n);
    rows_t r = { out, out != NULL ? cap : 0u };
    return i < 0 ? -1 : scene_walk(i, row_record, &r);
}

int32_t moycore_scene_load(const char *name, size_t n)
{
    int i = name != NULL ? scene_at(name, n) : -1;
    if (i < 0) return -1;
    g_scenes->active = i;
    return scene_walk(i, NULL, NULL);
}

int32_t moycore_scene_name(int32_t i, uint8_t *dst, uint32_t cap)
{
    const moycore_scenes_t *s = g_scenes;
    if (s == NULL || i < 0 || i >= s->n) return -1;
    size_t n = strlen(s->name[i]);
    if (dst != NULL) memcpy(dst, s->name[i], n < cap ? n : cap);
    return (int32_t)n;
}

typedef struct {
    int32_t want;
    const char *o, *oe;
} pick_t;

static int row_pick(void *ctx, int32_t k, const char *o, const char *oe)
{
    pick_t *p = (pick_t *)ctx;
    if (k != p->want) return 0;
    p->o = o;
    p->oe = oe;
    return 1;
}

int32_t moycore_scene_flags(const char *name, size_t n, int32_t i, uint8_t *dst, uint32_t cap)
{
    int si = scene_at(name, n);
    pick_t p = { i, NULL, NULL };
    const char *v, *ve;
    if (si < 0 || i < 0) return -1;
    scene_walk(si, row_pick, &p);
    if (p.o == NULL) return -1;
    if (!moy_json_get(p.o, p.oe, "flags", &v, &ve) || moy_json_kind(v, ve) != MOY_JSON_OBJ)
        return 0;
    size_t len = (size_t)(ve - v);
    if (dst != NULL) memcpy(dst, v, len < cap ? len : cap);
    return (int32_t)len;
}

// __layer_new(w, h) -> the layer's handle, its pixels parked for the
// prelude's __layer_canvas, which make_layer calls next; nil where the console
// declines it (SPEC.md 6): a size that is none, or no memory for it.
static int l_layer_new(lua_State *L)
{
    lua_Integer w = luaL_checkinteger(L, 1), h = luaL_checkinteger(L, 2);
    moy_pixel *pix;
    uint32_t buf;
    if (w <= 0 || h <= 0 || w > 4096 || h > 4096) return 0;
    if (g_nlay == g_caplay) {
        int cap = g_caplay ? g_caplay * 2 : 8;
        mc_layer_t *t = (mc_layer_t *)media_alloc((size_t)cap * sizeof(*t));
        if (!t) return 0;
        if (g_lay) memcpy(t, g_lay, (size_t)g_nlay * sizeof(*t));
        media_free(g_lay);
        g_lay = t;
        g_caplay = cap;
    }
    pix = (moy_pixel *)px_alloc((size_t)w * (size_t)h * sizeof(moy_pixel), MOY_ROLE_LAYER, &buf);
    if (!pix) return 0;
    g_lay[g_nlay].pix = pix;
    g_lay[g_nlay].buf = buf;
    g_lay[g_nlay].w = (int)w;
    g_lay[g_nlay].h = (int)h;
    moycore_layers_park(&RUN.layers, pix, (size_t)w * (size_t)h * sizeof(moy_pixel),
                        (int)w, (int)h);
    lua_pushinteger(L, g_nlay++);
    return 1;
}

int moycore_lua_layer(int i, moy_pixel **pix, int *w, int *h)
{
    if (i < 0 || i >= g_nlay) return -1;
    *pix = g_lay[i].pix;
    *w = g_lay[i].w;
    *h = g_lay[i].h;
    return 0;
}

// A paint image drawn by the screen's own spr and sspr (docs/moy_cart_api.md,
// "Images"): libmoy's verbs are wrapped once, at the open, by C functions
// that take an image -- the prelude's `{ __img = handle }` -- as the first
// argument and hand every other call to libmoy's function unchanged, its
// stack untouched. The image is drawn by libmoy's moy_bitmap_sspr onto the
// console's current canvas, so a layer method (moycore_layers.h, which points
// the console at the layer for the call) draws it onto the layer under the
// layer's own camera, clip, pal and palt.
static lua_CFunction g_spr_c, g_sspr_c;   // libmoy's own, the same in every VM

// The image argument decoded (THE INDICES ARE A CACHE), or NULL: not an
// image, or not a picture. No memory to decode it again is the cart's error.
static const mc_image_t *arg_image(lua_State *L)
{
    mc_image_t *im;
    lua_getfield(L, 1, "__img");
    im = lua_isinteger(L, -1) ? image_row(lua_tointeger(L, -1)) : NULL;
    lua_pop(L, 1);
    if (im == NULL || image_pixels(im)) return im;
    if (!im->bad) luaL_error(L, "image: out of memory for \"%s\"", im->name);
    return NULL;
}

static int arg_int(lua_State *L, int i, int dflt)
{
    lua_Number v;
    if (lua_isnoneornil(L, i)) return dflt;
    v = luaL_checknumber(L, i);
    if (!(v == v) || v > (lua_Number)1e9f || v < (lua_Number)-1e9f)
        return luaL_error(L, "image: argument %d is not a number", i);
    return (int)v;                       // toward zero, as int()
}

static void image_draw(lua_State *L, const mc_image_t *im, int sx, int sy, int sw,
                       int sh, int dx, int dy, int dw, int dh, int ck, int flip)
{
    moy_canvas *c = RUN.c.con.canvas;     // the screen's, or a layer method's
    moy_bitmap b;
    (void)L;
    if (c == NULL) return;
    b.pix = im->pix;
    b.w = (int)im->w;
    b.h = (int)im->h;
    moy_bitmap_sspr(c, &b, sx, sy, sw, sh, dx, dy, dw, dh, ck, flip);
}

// spr(image, x, y): the whole picture at x, y. A tile number is libmoy's spr.
static int l_spr_img(lua_State *L)
{
    const mc_image_t *im;
    if (lua_type(L, 1) != LUA_TTABLE) return g_spr_c(L);
    if (lua_gettop(L) > 3)
        return luaL_error(L, "spr: an image takes x and y alone; "
                             "sspr(image, ...) keys, flips and scales it");
    im = arg_image(L);
    if (im)
        image_draw(L, im, 0, 0, (int)im->w, (int)im->h, arg_int(L, 2, 0), arg_int(L, 3, 0),
                   (int)im->w, (int)im->h, -1, 0);
    return 0;
}

// sspr(image, sx, sy, sw, sh, dx, dy[, dw, dh, colorkey, flip]): sspr's
// stretch sampled from the picture. Sheet coordinates are libmoy's sspr.
static int l_sspr_img(lua_State *L)
{
    const mc_image_t *im;
    int sw, sh;
    if (lua_type(L, 1) != LUA_TTABLE) return g_sspr_c(L);
    im = arg_image(L);
    if (!im) return 0;
    sw = arg_int(L, 4, 0);
    sh = arg_int(L, 5, 0);
    image_draw(L, im, arg_int(L, 2, 0), arg_int(L, 3, 0), sw, sh,
               arg_int(L, 6, 0), arg_int(L, 7, 0), arg_int(L, 8, sw), arg_int(L, 9, sh),
               arg_int(L, 10, -1), arg_int(L, 11, 0));
    return 0;
}

// Wrap the global `name` (libmoy's C function) with `fn`, keeping libmoy's in
// `*keep`. A global that is not a C function (a cart prelude that replaced
// it) is left as it stands.
static void wrap_verb(lua_State *L, const char *name, lua_CFunction fn, lua_CFunction *keep)
{
    lua_CFunction f;
    lua_getglobal(L, name);
    f = lua_tocfunction(L, -1);
    lua_pop(L, 1);
    if (f == NULL || f == fn) return;
    *keep = f;
    lua_pushcfunction(L, fn);
    lua_setglobal(L, name);
}

// The prelude's background (docs/moy_cart_api.md): __backdrop(fn) draws the
// screen with fn() before each _draw, in place of libmoy's colour;
// __backdrop(nil) leaves it with neither.
static const char BACKDROP[] = "moycore.backdrop";

static int l_backdrop(lua_State *L)
{
    lua_settop(L, 1);
    RUN.c.con.has_bg = 0;
    RUN.backdrop = lua_isfunction(L, 1);
    lua_setfield(L, LUA_REGISTRYINDEX, BACKDROP);
    return 0;
}

static int draw_backdrop(char *err, size_t n)
{
    lua_State *L = RUN.L;
    lua_getfield(L, LUA_REGISTRYINDEX, BACKDROP);
    if (lua_pcall(L, 0, 0, 0) == LUA_OK) return 0;
    snprintf(err, n, "%s", lua_tostring(L, -1));
    lua_pop(L, 1);
    return -1;
}

// btn(name) and btnp(name), with no player: any controller's, as a Python
// cart's (docs/moy_cart_api.md, Input); libmoy's own default is player 0.
static lua_CFunction g_btn_c, g_btnp_c;

static int any_player(lua_State *L, lua_CFunction btn)
{
    if (lua_isnoneornil(L, 2)) {
        lua_settop(L, 1);
        lua_pushinteger(L, -1);
    }
    return btn(L);
}

static int l_btn_any(lua_State *L) { return any_player(L, g_btn_c); }
static int l_btnp_any(lua_State *L) { return any_player(L, g_btnp_c); }

// A board whose games draw straight into its panel's buffers moves the run's
// drawing at its first cover (moycore_layers.h's `cover`).
uint16_t *moy_glass_k_cover(const uint16_t *px);
#pragma weak moy_glass_k_cover

static lua_CFunction g_cls_c, g_rect_c;

static int l_cls_cover(lua_State *L)
{
    moycore_layers_cover(&RUN.layers);
    return g_cls_c(L);
}

// The numbers as libmoy's argi() takes them.
static int l_rect_cover(lua_State *L)
{
    if (moycore_rect_covers(RUN.c.con.canvas, (int)lua_tonumber(L, 1), (int)lua_tonumber(L, 2),
                            (int)lua_tonumber(L, 3), (int)lua_tonumber(L, 4))) {
        moycore_layers_cover(&RUN.layers);
    }
    return g_rect_c(L);
}

static void media_open(lua_State *L)
{
    RUN.layers.cover = moy_glass_k_cover;
    if (moy_glass_k_cover != NULL) {
        wrap_verb(L, "cls", l_cls_cover, &g_cls_c);
        wrap_verb(L, "rect", l_rect_cover, &g_rect_c);
    }
    wrap_verb(L, "btn", l_btn_any, &g_btn_c);
    wrap_verb(L, "btnp", l_btnp_any, &g_btnp_c);
    RUN.backdrop = 0;
    lua_pushcfunction(L, l_backdrop);
    lua_setglobal(L, "__backdrop");
    lua_pushcfunction(L, l_image_handle);
    lua_setglobal(L, "__image_handle");
    lua_pushcfunction(L, l_layer_new);
    lua_setglobal(L, "__layer_new");
    wrap_verb(L, "spr", l_spr_img, &g_spr_c);
    wrap_verb(L, "sspr", l_sspr_img, &g_sspr_c);
    if (g_scenes == NULL) g_scenes = (moycore_scenes_t *)media_alloc(sizeof(*g_scenes));
    moycore_scene_open(L, g_scenes);
}

// The app ABI's Lua face (native/moy_app/moy_app_lua.h): the role names of
// the app's run, opened before the cart can capture a global. Weak: an image
// without native/moy_app opens none.
#if __has_include("moy_app_lua.h")
#include "moy_app_lua.h"
#else
int moy_app_lua_open(lua_State *L, const struct moy_app_run *run);
#endif
#pragma weak moy_app_lua_open

static int l_own(lua_State *L)
{
    moycore_mb_open(L, &RUN.mb, (uint32_t)lua_tointeger(L, 1), moycore_mb_call);
    RUN.mb_open = 1;
    return 0;
}

int moycore_lua_own(uint32_t pid, char *err, size_t n)
{
    if (RUN.L == NULL) {
        put_err(err, n, "moycore: no VM");
        return -1;
    }
    RUN.own = pid;
    lua_pushcfunction(RUN.L, l_own);
    lua_pushinteger(RUN.L, (lua_Integer)pid);
    if (lua_pcall(RUN.L, 1, 0, 0) != LUA_OK) {
        const char *m = lua_tostring(RUN.L, -1);
        put_err(err, n, m != NULL ? m : "moycore: no moybyte table");
        lua_pop(RUN.L, 1);
        return -1;
    }
    return 0;
}

int moycore_lua_world2d(const int *cfg, char *err, size_t n)
{
#if MOYCORE_WORLD
    const moy_canvas *cv = RUN.c.con.canvas;
    if (cv == NULL || RUN.world != NULL) {
        put_err(err, n, "moycore: no run for a world");
        return -1;
    }
    moy_world_cfg_t c = { .actors = cfg[0], .events = cfg[1], .solid = cfg[2], .side = cfg[3] != 0,
                          .bounded = cfg[4] != 0, .w = cv->w, .h = cv->h };
    memcpy(c.bounds, cfg + 5, sizeof(c.bounds));
    RUN.world = moycore_world_open(RUN.L, &c, err, n);
    return RUN.world != NULL ? 0 : -1;
#else
    (void)cfg;
    put_err(err, n, "this build has no event world");
    return -1;
#endif
}

int moycore_lua_step(int run, char *err, size_t n)
{
    int due = !RUN.stepped;
    RUN.stepped = 1;
#if MOYCORE_WORLD
    if (run && due && RUN.world != NULL) return moycore_world_step(RUN.world, err, n);
#else
    (void)run; (void)due; (void)err; (void)n;
#endif
    return 0;
}

uint32_t moycore_lua_world2d_digest(void)
{
#if MOYCORE_WORLD
    if (moycore_RUN.world != NULL) return moycore_world_digest(moycore_RUN.world);
#endif
    return 0u;
}

int moycore_lua_call(const char *fn, const char *json, size_t len, char *err, size_t n)
{
    if (RUN.L == NULL) return 0;
    return moycore_mb_global(RUN.L, fn, json, len, err, n);
}

// The code area's extents the run's VM pointed into given back, once it has
// closed (moy_code_uses.h): an install's eviction may take them now.
static void code_let_go(void)
{
    if (moy_code_uses_end != NULL) moy_code_uses_end(&RUN.code);
    RUN.code.n = 0;
}

int moycore_lua_open(const struct moy_app_run *app, const void *const *rom, int nrom,
                     char *err, size_t n)
{
    RUN.L = lua_newstaterom(l_alloc, NULL, rom, nrom);
    if (RUN.L == NULL) {
        put_err(err, n, "moycore: no VM");
        return -1;
    }
    moycore_lua_sandbox(RUN.L);
    if (moy_lua_open(RUN.L, &RUN.c.con) != 0) {
        lua_close(RUN.L);
        RUN.L = NULL;
        code_let_go();
#if MOYCORE_POOL
        if (!any_vm()) pool_release();   // a run that never opened still owns chunks
#endif
        put_err(err, n, "moycore: sandbox failed");
        return -1;
    }
    // The p8 shim's helpers, installed before anything the cart can capture.
    // Plain globals, not verb shadows: the shim's own map() picks them up
    // nil-safely and the console's map() is untouched.
    lua_pushcfunction(RUN.L, l_map_masked);
    lua_setglobal(RUN.L, "__moy_map_masked");
    lua_pushcfunction(RUN.L, l_map_flags);
    lua_setglobal(RUN.L, "__moy_map_flags");
    // The layer glue's two natives, captured and cleared by the prelude.
    moycore_layers_open(RUN.L, &RUN.layers, &RUN.c.con);
    moycore_superset_open(RUN.L);
#if MOYCORE_UITREE
    moycore_uitree_open(RUN.L);
#endif
    media_open(RUN.L);
    if (moy_app_lua_open != NULL) moy_app_lua_open(RUN.L, app);
    moy_proc_bind(RUN.proc, RUN.L, app);
    // ONE table: libmoy's fget/fset/map(..., layers) and the p8 shim's masked
    // walk read the same 512 bytes, seeded from the cart's file. The shim's
    // __moy_map_flags(gff) overwrites it at cart boot, which is what a p8
    // import wants -- its flags ride in the shim, not in a sidecar.
    RUN.c.con.flags = RUN.c.flags;
    // The PICO-8 machine, opened for every run that has its buffers: the shim
    // probes for it, a moy cart never sees the globals it does not ask for. No
    // buffers means no machine and the shim's sparse table -- never a failed
    // run.
    g_p8mem = g_p8_next_mem;
    g_p8rom = g_p8_next_rom;
    if (g_p8mem) moy_p8_open(RUN.L, &RUN.c.con, &g_p8, g_p8mem, g_p8rom);
    g_gc_gen = 0;                    // a fresh lua_State is incremental
    return 0;
}

int moycore_lua_exec(const char *src, size_t len, const char *name, char *err, size_t n)
{
    if (luaL_loadbufferx(RUN.L, src, len, name, "t") != LUA_OK
        || lua_pcall(RUN.L, 0, 0, 0) != LUA_OK) {
        put_err(err, n, lua_tostring(RUN.L, -1));
        lua_pop(RUN.L, 1);
        return -1;
    }
    return 0;
}

int moycore_lua_exec_from(lua_Reader read, void *ud, const char *name, char *err, size_t n)
{
    if (lua_load(RUN.L, read, ud, name, "t") != LUA_OK
        || lua_pcall(RUN.L, 0, 0, 0) != LUA_OK) {
        put_err(err, n, lua_tostring(RUN.L, -1));
        lua_pop(RUN.L, 1);
        return -1;
    }
    return 0;
}

// moycore_lua_exec_file's reader: the folder's files, the piece the parser
// holds, and how far into the script it has read.
#define FILE_PIECE 4096u
typedef struct {
    struct moycore_files *s;
    const char *file;
    size_t fn;
    uint32_t at;
    char *piece;
    struct moy_proof_read *proof;
} file_chunk_t;

static const char *file_piece(lua_State *L, void *ud, size_t *size)
{
    (void)L;
    file_chunk_t *z = (file_chunk_t *)ud;
    int32_t got = moycore_files_read(z->s, z->file, z->fn, z->at, (uint8_t *)z->piece, FILE_PIECE);
    *size = got > 0 ? (size_t)got : 0;
    z->at += (uint32_t)*size;
    if (z->proof != NULL) moy_proof_add(z->proof, z->piece, *size);
    return *size ? z->piece : NULL;
}

static int exec_file(const char *dir, const char *file, const char *name, struct moy_proof_read *proof,
                     char *err, size_t n)
{
    file_chunk_t z = { NULL, file, strlen(file), 0, NULL, proof };
    if (RUN.pack == NULL) RUN.pack = moycore_files_open(dir, NULL, 0);
    z.s = RUN.pack;
    if (z.s == NULL || (z.piece = (char *)media_alloc(FILE_PIECE)) == NULL) {
        put_err(err, n, "moycore: the cart's script does not read");
        return -1;
    }
    int rc = moycore_lua_exec_from(file_piece, &z, name, err, n);
    media_free(z.piece);
    return rc;
}

int moycore_lua_exec_file(const char *dir, const char *file, const char *name, char *err, size_t n)
{
    return exec_file(dir, file, name, NULL, err, n);
}

int moycore_lua_exec_fixed(const char *chunk, size_t len, const void *rom, const char *name,
                           char *err, size_t n)
{
    int rc = rom != NULL && lua_romheld(RUN.L, rom)
        ? lua_loadrom(RUN.L, rom)
        : luaL_loadbufferx(RUN.L, chunk, len, name, "bf");
    if (rc != LUA_OK
        || lua_pcall(RUN.L, 0, 0, 0) != LUA_OK) {
        put_err(err, n, lua_tostring(RUN.L, -1));
        lua_pop(RUN.L, 1);
        return -1;
    }
    return 0;
}

#if LUA_PLAY
// The code area's Lua extents (native/moy_store/moy_code.h), where the image
// has an area.
bool moy_code_chunk(uint32_t at, const uint8_t **p, size_t *n, moy_code_uses_t *u);
int moy_code_image(uint32_t at, const uint32_t *after, int nafter, const void **img,
                   moy_code_uses_t *u);
#pragma weak moy_code_chunk
#pragma weak moy_code_image

int moycore_lua_scripts(const moy_play_scripts_t *s, char *err, size_t n)
{
    char name[MOY_PLAY_SCRIPT_MAX + 1];
    for (int i = 0; i < s->n; i++) {
        if (i == s->main) snprintf(name, sizeof name, "@cart");
        else snprintf(name, sizeof name, "@%s", s->name[i]);
        int rc;
        struct moy_proof_read *proof = moy_proof_open != NULL ? moy_proof_open(RUN.own) : NULL;
        if (s->at[i] != 0u) {
            const uint8_t *chunk;
            size_t len;
            const void *img = NULL;
            if (moy_code_chunk == NULL || !moy_code_chunk(s->at[i], &chunk, &len, &RUN.code)) {
                put_err(err, n, "moycore: no installed chunk there");
                if (proof != NULL) moy_proof_close(proof);
                return -1;
            }
            if (moy_code_image != NULL && moy_code_image(s->at[i], NULL, 0, &img, &RUN.code) != 0)
                img = NULL;
            if (proof != NULL) moy_proof_add(proof, chunk, len + MOYCORE_CHUNK_SIG);
            rc = moycore_lua_exec_fixed((const char *)chunk, len, img, name, err, n);
        } else {
            rc = exec_file(s->folder, s->name[i], name, proof, err, n);
        }
        if (proof != NULL) moy_proof_close(proof);
        if (rc != 0) return -1;
    }
    return 0;
}
#else
int moycore_lua_scripts(const struct moy_play_scripts *s, char *err, size_t n)
{
    (void)s;
    snprintf(err, n, "this image runs no cart");
    return 1;
}
#endif

void moycore_lua_load_begin(void)
{
    HOOK(load_begin, RUN.L);
}

int moycore_lua_layout(int32_t w, int32_t h, int32_t fs, char *err, size_t n)
{
    lua_State *L = RUN.L;
    if (!L) {
        put_err(err, n, "moycore: no VM");
        return -1;
    }
    if (lua_getglobal(L, "_layout") != LUA_TFUNCTION) {
        lua_pop(L, 1);
        return 0;
    }
    lua_pushinteger(L, w);
    lua_pushinteger(L, h);
    lua_pushinteger(L, fs);
    if (lua_pcall(L, 3, 0, 0) != LUA_OK) {
        const char *msg = lua_tostring(L, -1);
        // quit() is an ending, not a failure, as in libmoy's hooks.
        int quit = msg && strstr(msg, "moy.quit");
        if (!quit) put_err(err, n, msg);
        lua_pop(L, 1);
        return quit ? 1 : -1;
    }
    return 1;
}

int moycore_lua_load_finish(const int32_t *layout, char *err, size_t n)
{
    HOOK(load_end, RUN.L);
    // _init runs here, before any tick has stamped the frame base, and it may
    // call time(). Stamp it now so the elapsed term starts from zero instead
    // of from whatever the counter last held.
    moycore_run_tick_begin();
    if (layout && moycore_lua_layout(layout[0], layout[1], layout[2], err, n) < 0) {
        return -1;
    }
    if (moy_lua_init(RUN.L, err, n) != 0) {
        return -1;
    }
    // The parse burst is over, and it is the run's high-water mark: a 130KB
    // source becomes tokens, short strings and tables that are all garbage by
    // the time _init returns. Nothing else collects here -- a Lua collector
    // only ever runs in steps at the allocator, and moy_lua_init does not
    // ask -- so the burst would sit in the pool until the cart's own churn
    // walked it out, one step at a time, holding chunks the frame loop is
    // about to need. One full collect, once, before the first frame; on moss
    // moss it is the difference between the cart loading and `not enough
    // memory`.
    (void)moycore_lua_settle(&RUN);
    // ...and then GENERATIONAL, because Lua's default INCREMENTAL collector is
    // not incremental at a frame's scale. `incstep` paces itself against the
    // ALLOCATION RATE -- it does (stepmul/WORK2MEM) work units per byte the
    // cart allocates, 12.5 of them at the default stepmul, i.e. about a
    // hundred bytes of traversal per byte allocated -- so once a cycle starts
    // it walks a heap several times over within one frame's worth of churn and
    // the cart pays the whole cycle as ONE stop-the-world pause. `gcstepsize`
    // does not divide it: it sets how often a step runs, never how much of the
    // cycle is left to do, and lowering it measured NULL. A minor collection
    // instead traverses only what was allocated since the last one, which is a
    // frame's worth by construction.
    //
    // That cycle was #107's residual stutter, and on glass (P4, dank tomb)
    // one 60s soak of it held one 42ms frame in every ~49 -- a
    // dropped tick at the cart's 60Hz logic, and felt. The same soak
    // generational held none above 27ms, with the VM's heap peak a third
    // lower; #107 carries the arms.
    //
    // What outlives two minor collections goes only at a major one, which by
    // default waits for the heap to double. An app builds a page's tables anew
    // at each change and stands beside its pictures, so its majors come at half
    // as much again: at the default Moy Home's 1.2 MB grew to 2.5.
    lua_gc_apply(RUN.L, 3, -1, RUN.own ? MOYCORE_APP_GC_MAJOR : -1, -1);
    // AFTER that collect, never before: an armed `stop` has to not apply to
    // the load burst, which is the run's high-water mark and the one thing
    // that must still be collected. And after the line above, so `luagc inc`
    // can put a run back on the default schedule for an A/B.
    if (g_gc_mode >= 0) lua_gc_apply(RUN.L, g_gc_mode, g_gc_a, g_gc_b, g_gc_c);
    return 0;
}

static uint32_t dig_mix(uint32_t h)
{
    h ^= h >> 16; h *= 0x7feb352du;
    h ^= h >> 15; h *= 0x846ca68bu;
    h ^= h >> 16;
    return h;
}

static uint32_t dig_bytes(uint32_t h, const void *p, size_t n)
{
    const uint8_t *b = (const uint8_t *)p;
    for (size_t i = 0; i < n; i++) h = (h ^ b[i]) * 16777619u;
    return h;
}

// The value at `idx`: 0 for what is not data (the entry is skipped).
static uint32_t dig_value(lua_State *L, int idx, int depth)
{
    switch (lua_type(L, idx)) {
        case LUA_TNUMBER:
            if (lua_isinteger(L, idx)) {
                lua_Integer v = lua_tointeger(L, idx);
                return dig_mix(dig_bytes(0x1000193u, &v, sizeof(v)));
            } else {
                lua_Number v = lua_tonumber(L, idx);
                return dig_mix(dig_bytes(0x2000193u, &v, sizeof(v)));
            }
        case LUA_TSTRING: {
            size_t n;
            const char *t = lua_tolstring(L, idx, &n);
            return dig_mix(dig_bytes(0x3000193u, t, n));
        }
        case LUA_TBOOLEAN:
            return dig_mix(0x4000193u + (uint32_t)lua_toboolean(L, idx));
        case LUA_TTABLE: {
            uint32_t sum = 0x5000193u;
            if (depth <= 0 || !lua_checkstack(L, 3)) return dig_mix(sum);
            int t = lua_absindex(L, idx);
            lua_pushnil(L);
            while (lua_next(L, t) != 0) {
                uint32_t v = dig_value(L, -1, depth - 1);
                uint32_t k = v ? dig_value(L, -2, 0) : 0u;
                if (v != 0u && k != 0u) sum += dig_mix(k * 31u + v);
                lua_pop(L, 1);
            }
            return dig_mix(sum);
        }
        default:
            return 0u;
    }
}

uint32_t moycore_lua_digest(void)
{
    lua_State *L = moycore_RUN.L;
    if (L == NULL || !lua_checkstack(L, 4)) return 0u;
    int top = lua_gettop(L);
    uint32_t sum = 0x6000193u;
    lua_rawgeti(L, LUA_REGISTRYINDEX, LUA_RIDX_GLOBALS);
    int g = lua_gettop(L);
    lua_pushnil(L);
    while (lua_next(L, g) != 0) {
        if (lua_type(L, -2) == LUA_TSTRING && !lua_rawequal(L, -1, g)) {
            uint32_t v = dig_value(L, -1, 3);
            if (v != 0u) sum += dig_mix(dig_value(L, -2, 0) * 31u + v);
        }
        lua_pop(L, 1);
    }
    lua_settop(L, top);
    sum += moycore_lua_world2d_digest();      // its actors: a world cart's `stage` is a global
    return sum ? sum : 1u;
}

int moycore_lua_tree(int32_t out[2])
{
    out[0] = RUN.tree[0];
    out[1] = RUN.tree[1];
    RUN.tree[0] = 0;
    return out[0] > 0;
}

void moycore_lua_menu(moycore_run *r, int index)
{
    if (index > 0 && index <= MOY_MENU_ROWS) {
        r->menu[r->menu[0] != 0u] = (uint8_t)index;
    }
}

// The rows chosen since the last tick, heard. 0, or -1 with `err`.
static int menu_serve(char *err, size_t n)
{
    for (int i = 0; i < 2; i++) {
        int row = RUN.menu[i];
        RUN.menu[i] = 0;
        if (row == 0) continue;
        if (moy_lua_menu_label(RUN.L, row) != NULL
                && moy_lua_menu(RUN.L, row, err, n) != 0) {
            return -1;
        }
    }
    return 0;
}

int moycore_lua_tick(float dt, int draw, char *err, size_t n)
{
    // The hooks bracket the cart's OWN halves and nothing else: a frame that
    // errors out never reaches frame_end, because half a tick would move the
    // profilers' ratios without being a tick.
    uint32_t pm[4];
    // The run's wakes gone off since its last frame (moycore_moybyte.h),
    // before its _update: what one raises is the frame's error.
    if (RUN.mb_open && moycore_mb_serve(RUN.L, &RUN.mb, err, n) < 0) {
        return -1;
    }
    if (RUN.menu[0] != 0u && menu_serve(err, n) != 0) {
        return -1;
    }
    HOOK(frame_begin, pm);
    uint32_t t0 = moycore_run_now_us();
#if MOYCORE_WORLD
    if (RUN.world != NULL) moycore_world_begin(RUN.world, dt);
#endif
    RUN.stepped = 0;
    if (moy_lua_update(RUN.L, dt, err, n) != 0 || moycore_lua_step(1, err, n) != 0) {
        return -1;
    }
    uint32_t t1 = moycore_run_now_us();
    HOOK(frame_mid, pm);
    if (draw && (RUN.backdrop || RUN.c.con.has_bg)) moycore_layers_cover(&RUN.layers);
    if (draw && ((RUN.backdrop && draw_backdrop(err, n) != 0) || moy_lua_draw(RUN.L, err, n) != 0)) {
        return -1;
    }
    moycore_run_set_split(t1 - t0, draw ? moycore_run_now_us() - t1 : 0);
    HOOK(frame_end, draw, pm);
    return 0;
}

// -- the runaway watch's Lua half (moy_play.h's RUNAWAY WATCH) ---------------------
//
// A count hook, set from the watcher's task with lua_sethook -- which Lua
// allows from outside the running thread (lua.c's SIGINT handler does it), and
// which a running loop notices because every backward jump re-reads the trap.
// It raises at the cart's next instruction with the line it is on, in Lua's
// own `chunk:N:` form, so the Player and crash-to-code read it as any raise.
// It stays set until the frame is over: a cart that catches it with pcall
// raises again at its next instruction outside the pcall. Carts cannot reach
// it: no cart has the debug library.

static char g_stuck_what[96];

static void stuck_hook(lua_State *L, lua_Debug *ar)
{
    int line = -1;
    const char *src = "cart";
    if (lua_getinfo(L, "Sl", ar)) {
        line = ar->currentline;
        src = ar->short_src;
    }
    if (line > 0) {
        lua_pushfstring(L, "%s:%d: %s", src, line, g_stuck_what);
    } else {
        lua_pushstring(L, g_stuck_what);
    }
    lua_error(L);
}

void moycore_lua_stuck(const char *what)
{
    snprintf(g_stuck_what, sizeof(g_stuck_what), "%s", what != NULL ? what : "stuck");
    if (RUN.L) lua_sethook(RUN.L, stuck_hook, LUA_MASKCOUNT, 1);
}

void moycore_lua_unstuck(void)
{
    if (RUN.L) lua_sethook(RUN.L, NULL, 0, 0);
}

void moycore_lua_close(void)
{
    if (RUN.L && RUN.mb_open) {
        lua_settop(RUN.L, 0);
        moycore_mb_end(RUN.L, &RUN.mb);
    }
    RUN.mb_open = 0;
    if (RUN.L) {
        // Its process row names its state no longer: a process that outlives
        // its run (ended, not yet reaped) must not answer for the next engine
        // allocated where this state was (moy_proc_of_engine).
        uint32_t ph = moy_proc_of_engine(RUN.L);
        if (ph) moy_proc_bind(ph, NULL, NULL);
        lua_close(RUN.L);
    }
    RUN.L = NULL;
#if MOYCORE_WORLD
    moycore_world_close(RUN.world);
    RUN.world = NULL;
#endif
    code_let_go();
    moycore_files_bind(&RUN.c.con, &RUN.files, NULL, NULL, 0);
    media_release();                 // after the VM: its canvases point at the layers
#if MOYCORE_POOL
    // AFTER lua_close, never before: until it returns, the chunks still hold
    // live Lua objects. Nothing may survive a run -- a cart that churned its
    // way to twenty chunks must not keep them while the launcher is up -- and
    // the chunks are every state's, so the last VM's close gives them back.
    if (!any_vm()) pool_release();
#endif
}
