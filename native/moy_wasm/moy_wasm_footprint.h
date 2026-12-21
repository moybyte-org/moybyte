// What a compiled cart's load takes from the heap, by the engine's own sizing.
//
// The engine allocates by these (modmoy_wasm.c: the pool, the block a module
// file is read into) and reports them before a load (moy_wasm.footprint), so
// the Player can refuse a cart the board cannot fit with a notice rather than
// a failed load. The host twin (runtime/moyhost_wasm.c) compiles this same
// file, so a host with a configured limit refuses by the same arithmetic.
//
// A board overrides a setting in its mpconfigboard.h, which is read before
// this file.

#ifndef MOY_WASM_FOOTPRINT_H
#define MOY_WASM_FOOTPRINT_H

#include <stdbool.h>
#include <stdint.h>

// The run thread's stack: its size, and whether it lives in PSRAM. Each board
// sets both with the measurement that chose them beside the setting.
#ifndef MOY_WASM_STACK_BYTES
#define MOY_WASM_STACK_BYTES (16 * 1024)
#endif
#ifndef MOY_WASM_STACK_PSRAM
#define MOY_WASM_STACK_PSRAM (1)
#endif

// The runtime's allocator pool, PSRAM, held only while a run is live. It
// carries the module's and the instance's structures, the loader's copies of
// the data segments and its relocation tables while it relocates, and the
// exec env; the text and the linear memory are separate PSRAM mappings. The
// pool is MOY_WASM_POOL_BYTES plus one byte in MOY_WASM_POOL_SHARE of the
// module's. The load's peak follows the data segments and the relocations
// rather than the text, so the fixed part carries most of it and a board
// whose loader holds more sets its own (the P4 boards' mpconfigboard.h, with
// Doom's measurements). start()'s `pool` argument measures a module against
// it: the run's `pool_peak` under a larger pool is what the rule must hold.
#ifndef MOY_WASM_POOL_BYTES
#define MOY_WASM_POOL_BYTES (256 * 1024)
#endif
#ifndef MOY_WASM_POOL_SHARE
#define MOY_WASM_POOL_SHARE 4
#endif

// The runtime pool for a module of `module_len` bytes.
static inline uint64_t moy_wasm_pool_bytes(uint64_t module_len)
{
    return MOY_WASM_POOL_BYTES + module_len / MOY_WASM_POOL_SHARE;
}

// The runtime pool for an INTERPRETED session (main.wasm, no AOT module for
// this console): its own, smaller rule -- the classic interpreter's load
// keeps the whole parsed module (every function's bytecode, the loader's
// per-function block-address cache) in the pool for the run's life, but that
// shape measures SMALLER than AOT's relocation and symbol tables, which the
// rule above is sized for and an interpreted session never builds. The base
// and the share below clear the hello cart, Jet Teapot and ESP 88's measured
// `pool_peak` (moy_wasm.start(path, "_init", pool=<big>), a T-Deck and a
// Waveshare P4, 2026-10-01) with 1.4-2.5x margin; the peaks themselves are
// #158's, not restated here.
// The wasm stack of an interpreted session's exec env: WAMR's classic
// interpreter keeps every frame's locals and operands on it, where an AOT
// module runs on the native stack, so C compiled to wasm (Retro-Go's cores)
// overflows the AOT session's 8 KB. The host's interpreter takes the same
// (runtime/host/moyhost_wasm.c's HW_STACK). The pool carries it twice: the
// instance's stack and the exec env's.
#ifndef MOY_WASM_INTERP_STACK
#define MOY_WASM_INTERP_STACK (64 * 1024)
#endif

#ifndef MOY_WASM_INTERP_POOL_BYTES
#define MOY_WASM_INTERP_POOL_BYTES (32 * 1024)
#endif
#ifndef MOY_WASM_INTERP_POOL_SHARE
#define MOY_WASM_INTERP_POOL_SHARE 6
#endif

// On a board with timed lanes (moy_wasm_session.h), each of a session's two
// lanes is a sibling instance and an exec env in the pool: an exec env's
// stack, its structures, and the sibling's per-function tables, which grow
// with the module. AOT's fixed part already holds them; the interpreter's
// rule adds them.
#ifndef MOY_WASM_TIMED_LANES
#define MOY_WASM_TIMED_LANES 0
#endif
#define MOY_WASM_TLANE_POOL (12 * 1024)

static inline uint64_t moy_wasm_interp_pool_bytes(uint64_t module_len)
{
    uint64_t lanes = MOY_WASM_TIMED_LANES
        ? 2u * (MOY_WASM_TLANE_POOL + module_len / MOY_WASM_INTERP_POOL_SHARE) : 0u;
    return MOY_WASM_INTERP_POOL_BYTES + 2u * MOY_WASM_INTERP_STACK
           + module_len / MOY_WASM_INTERP_POOL_SHARE + lanes;
}

// The free block the heap needs to serve an allocation of `n` bytes: TLSF
// rounds a request up to its size class's boundary (a thirty-second of the
// request) before it looks, and the mapping carries a header.
static inline uint64_t moy_wasm_heap_block(uint64_t n)
{
    return n + n / 32 + 1024;
}

// The block a module file is read into: one the linear memory of `memory`
// bytes fits once the file is freed, so the memory takes it back -- a file
// read into a block its own size leaves a hole below the text the linear
// memory cannot use. Never smaller than the file.
static inline uint64_t moy_wasm_file_block(uint64_t memory, uint64_t file_len)
{
    uint64_t b = memory ? moy_wasm_heap_block(memory) : 0;
    return b > file_len ? b : file_len;
}

// A block of `n` bytes as the heap must find it in one piece: none where it
// is made of PSRAM pages (`pages_from`: native/moy_pages/moy_pages.h's
// MOY_PAGES_MIN on a board with a page window, 0 where there is none), which
// a heap in pieces gives while the pieces add up.
static inline uint64_t moy_wasm_piece(uint64_t n, uint64_t pages_from)
{
    return pages_from && n >= pages_from ? 0 : n;
}

// The block a cart's module file is read into, as the engine sizes it: the
// file's own where the linear memory will be pages (it takes no block back),
// else moy_wasm_file_block's.
static inline uint64_t moy_wasm_file_read(uint64_t memory, uint64_t file_len,
                                          uint64_t pages_from)
{
    return moy_wasm_piece(memory, pages_from) || !memory
        ? moy_wasm_file_block(memory, file_len) : file_len;
}

// A load's footprint for a cart declaring `memory` bytes of linear memory
// whose module file is `module_len` bytes. `*total` is what the load holds at
// its peak: the file's block (which the linear memory takes back), the pool,
// the text and data the loader maps (at most the module's own size) and the
// run stack when it is in PSRAM. `*block` is the largest single free block
// that peak asks the heap for: the text always, and the file, the pool and
// the linear memory where they are not pages (`pages_from`, moy_wasm_piece).
static inline void moy_wasm_footprint(uint64_t memory, uint64_t module_len,
                                      uint64_t pages_from, uint64_t *total,
                                      uint64_t *block)
{
    uint64_t file = moy_wasm_file_block(memory, module_len);
    uint64_t pool = moy_wasm_pool_bytes(module_len);
    *total = file + pool + module_len + (MOY_WASM_STACK_PSRAM ? MOY_WASM_STACK_BYTES : 0);
    uint64_t big = moy_wasm_piece(moy_wasm_file_read(memory, module_len, pages_from), pages_from);
    uint64_t p = moy_wasm_piece(pool, pages_from);
    big = big > p ? big : p;
    *block = moy_wasm_heap_block(big > module_len ? big : module_len);
}

// THE SHAPES OF A LOAD: how a session holds its module decides what the load
// takes, and each fit check names the shape it sizes.
#define MOY_WASM_SHAPE_AOT 0       // an AOT module relocated into PSRAM, its file freed
#define MOY_WASM_SHAPE_INTERP 1    // main.wasm on the interpreter, its file kept
#define MOY_WASM_SHAPE_XIP 2       // an XIP module run from its file, kept in PSRAM
#define MOY_WASM_SHAPE_IN_PLACE 3  // an XIP module run in place from the code area

// The shape a session of the module file at `path` loads in (modmoy_wasm.c).
int moy_wasm_shape_of(const char *path);

// What an XIP module's load holds beside its text: the object data sections
// the loader maps (Doom's are a few KB: the stack-size table and a constant),
// held to a sixteenth of the module, which over-counts them.
static inline uint64_t moy_wasm_xip_data(uint64_t module_len)
{
    return module_len / 16;
}

// The bytes of a load's peak that are pages (moy_wasm_piece): the pool and,
// for AOT, the file or the linear memory, whichever is more (the file is
// freed before the memory is made); for the interpreter and an XIP module run
// from its file, the file and the memory both; in place, the memory. 0 on a
// board with no page window.
static inline uint64_t moy_wasm_paged(uint64_t memory, uint64_t module_len, int shape,
                                      uint64_t pages_from)
{
    if (!pages_from) {
        return 0;
    }
    bool interp = shape == MOY_WASM_SHAPE_INTERP;
    uint64_t file = shape == MOY_WASM_SHAPE_IN_PLACE ? 0
                    : shape == MOY_WASM_SHAPE_XIP ? module_len
                    : moy_wasm_file_read(memory, module_len, pages_from);
    uint64_t pool = interp ? moy_wasm_interp_pool_bytes(module_len)
                           : moy_wasm_pool_bytes(module_len);
    uint64_t f = moy_wasm_piece(file, pages_from) ? 0 : file;
    uint64_t m = moy_wasm_piece(memory, pages_from) ? 0 : memory;
    uint64_t p = moy_wasm_piece(pool, pages_from) ? 0 : pool;
    return p + (shape == MOY_WASM_SHAPE_AOT ? (f > m ? f : m) : f + m);
}

// The free PSRAM a load can count on for its `total`: all of `free_` where
// none of it is pages; else no more than the one-piece part and the whole
// pages the heap's free blocks hold (`room`, moy_pages_room) once its
// largest one-piece block, the text, has taken its place, which may cost
// that block and two pages of room. A heap in pieces too small for pages
// reads as less free than it holds, so the fit sends a load it would fail.
static inline uint64_t moy_wasm_usable(uint64_t free_, uint64_t room, uint64_t total,
                                       uint64_t paged, uint64_t block)
{
    if (paged == 0) {
        return free_;
    }
    uint64_t placed = block + 2u * 65536u;
    uint64_t u = (room > placed ? room - placed : 0) + (total > paged ? total - paged : 0);
    return u < free_ ? u : free_;
}

// Whether any of a load's peak is pages (moy_wasm_paged): a fit check that
// makes its room drops for whole pages then (moy_mem_drop's `pages`).
static inline bool moy_wasm_wants_pages(uint64_t memory, uint64_t module_len, int shape,
                                        uint64_t pages_from)
{
    return moy_wasm_paged(memory, module_len, shape, pages_from) != 0u;
}

// A load's footprint for an INTERPRETED session (main.wasm, no module for
// this console): unlike AOT's, the file is never freed back to the linear
// memory -- the classic interpreter walks bytecode out of it for the run's
// life (README.md's "A cart's module file is gone before its memory is
// allocated" is true for AOT, not this) -- so the file's block and the
// linear memory are two separate allocations, live together, on top of the
// interpreter's own (smaller) pool.
static inline void moy_wasm_interp_footprint(uint64_t memory, uint64_t module_len,
                                             uint64_t pages_from, uint64_t *total,
                                             uint64_t *block)
{
    uint64_t file = moy_wasm_file_block(memory, module_len);
    uint64_t mem = memory ? moy_wasm_heap_block(memory) : 0;
    uint64_t pool = moy_wasm_interp_pool_bytes(module_len);
    *total = file + mem + pool + (MOY_WASM_STACK_PSRAM ? MOY_WASM_STACK_BYTES : 0);
    uint64_t big = moy_wasm_piece(moy_wasm_file_read(memory, module_len, pages_from), pages_from);
    uint64_t m = moy_wasm_piece(mem, pages_from);
    uint64_t p = moy_wasm_piece(pool, pages_from);
    big = big > m ? big : m;
    big = big > p ? big : p;
    *block = big ? moy_wasm_heap_block(big) : 0;
}

// A load's footprint for an XIP module (native/moy_store/code_area.md,
// section 5): its text is never copied, so the load holds the module file
// only where it runs from that file (MOY_WASM_SHAPE_XIP, kept in PSRAM for
// the run, separate from the linear memory) and nothing for it in place
// (MOY_WASM_SHAPE_IN_PLACE); then the linear memory's own block, the pool,
// the data sections the loader maps and the run stack.
static inline void moy_wasm_xip_footprint(uint64_t memory, uint64_t module_len, bool in_place,
                                          uint64_t pages_from, uint64_t *total,
                                          uint64_t *block)
{
    uint64_t file = in_place ? 0 : module_len;
    uint64_t mem = memory ? moy_wasm_heap_block(memory) : 0;
    uint64_t pool = moy_wasm_pool_bytes(module_len);
    uint64_t data = moy_wasm_xip_data(module_len);
    *total = file + mem + pool + data + (MOY_WASM_STACK_PSRAM ? MOY_WASM_STACK_BYTES : 0);
    uint64_t big = moy_wasm_piece(file, pages_from);
    uint64_t m = moy_wasm_piece(mem, pages_from);
    uint64_t p = moy_wasm_piece(pool, pages_from);
    big = big > m ? big : m;
    big = big > p ? big : p;
    big = big > data ? big : data;
    *block = big ? moy_wasm_heap_block(big) : 0;
}

// A load's footprint in `shape` (MOY_WASM_SHAPE_*).
static inline void moy_wasm_shape_footprint(uint64_t memory, uint64_t module_len, int shape,
                                            uint64_t pages_from, uint64_t *total,
                                            uint64_t *block)
{
    if (shape == MOY_WASM_SHAPE_INTERP) {
        moy_wasm_interp_footprint(memory, module_len, pages_from, total, block);
    } else if (shape == MOY_WASM_SHAPE_AOT) {
        moy_wasm_footprint(memory, module_len, pages_from, total, block);
    } else {
        moy_wasm_xip_footprint(memory, module_len, shape == MOY_WASM_SHAPE_IN_PLACE,
                               pages_from, total, block);
    }
}

// The free PSRAM a cart's load can count on: moy_wasm_usable over the load's
// own footprint and the part of it that is pages, for a cart declaring
// `memory` bytes of linear memory whose module file is `module_len` bytes,
// in `shape` (MOY_WASM_SHAPE_*; a caller's interpreted-or-not flag is the
// first two). `free_` is the heap's free total and `room` the pages its free
// blocks hold (moy_pages_room). The one answer both fit checks read: the
// kernel's VM-stop verdict (native/moy_play/moy_play_stop.c) and the Player's
// (moy_wasm.usable).
static inline uint64_t moy_wasm_usable_free(uint64_t memory, uint64_t module_len, int shape,
                                            uint64_t pages_from, uint64_t free_,
                                            uint64_t room)
{
    uint64_t total, block;
    moy_wasm_shape_footprint(memory, module_len, shape, pages_from, &total, &block);
    uint64_t paged = moy_wasm_paged(memory, module_len, shape, pages_from);
    return moy_wasm_usable(free_, room, total, paged, block);
}

#endif
