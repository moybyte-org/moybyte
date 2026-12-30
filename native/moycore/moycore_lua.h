// moycore_lua: a Lua cart's VM over the console, with no MicroPython in it
// (docs/history/kernel_cartpath_2026-10.md §1, the modmoycore.c split).
//
// The cart's lua_State opened over moycore_run.c's console with libmoy's verb
// table, the p8 machine, the layer glue and the native superset; its chunks
// run as text; _init, then frames of _update and _draw; and the close. The
// VM's allocator lives here too: SRAM first above a floor, a small-object pool
// in PSRAM, and the census of both (README.md has the pool's design).
//
// What stays in modmoycore.c is the binding: the buffers Python hands over,
// register()'s trampolines into Python, and the profilers' surfaces. The
// profilers reach a load and a frame through the binding's hooks
// (moycore_lua_hooks), which do nothing while no profiler is armed.
//
// THE RUNS ARE ROWS: several runs are open at once, each a row of its own --
// its VM, its console, its layers, its paint images and scenes, its p8
// machine and its OWNER -- and `moycore_RUN` is the CURRENT row, the one
// every call below acts on. A caller makes its row current
// (moycore_run_use) before it calls in; a row is current on the VM's task
// alone, so nothing switches it under a call. The rows are MOYCORE_RUNS at
// most, each held only while its run is (moycore_run_new, moycore_run_end),
// internal SRAM first on a board, where the verbs read the console; while no
// run is, the current row is an idle one in PSRAM, made at the first ask and
// kept, so a call with no run reads zeros and the idle desk holds no row.
#ifndef MOYCORE_LUA_H
#define MOYCORE_LUA_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "lua.h"

#include "moy.h"
#include "moy_code_uses.h"
#include "moycore_layers.h"
#include "moycore_moybyte.h"
#include "moycore_run.h"

// MOYCORE_POOL=0 compiles the small-object pool out (the A/B; per-board
// verdicts do not transfer).
#ifndef MOYCORE_POOL
#define MOYCORE_POOL 1
#endif

#ifndef MOYCORE_RUNS
#define MOYCORE_RUNS 4          // the owner tags a run takes: cart, cart2..cart4
#endif
#if MOYCORE_RUNS > 8
#error "a run's handle carries its slot in three bits"
#endif

typedef struct moycore_run {
    lua_State  *L;               // the cart's VM; NULL for a compiled cart
    int         wasm;            // a compiled cart's session is open
    struct moycore_wrun *wr;     // a compiled run's state (moycore_wasm.c), or NULL
    moycore_run_t c;             // the console (moycore_run.h)
    moycore_layers layers;       // the cart's layers' canvases (moycore_layers.h)
    int         open;
    // The run's own media and machine (moycore_lua.c).
    moy_p8      p8;              // the PICO-8 machine's state
    uint8_t    *p8mem, *p8rom;   // its buffers, the caller's (moycore_lua_p8_memory)
    void       *imgs;            // the paint images' IMAGE table (moy_htab_t)
    size_t      img_held;        // the bytes their decoded indices hold
    void       *lay;             // the layers made here, `nlay` of `caplay`
    int         nlay, caplay;
    void       *scenes;          // the .moyscene texts (moycore_scenes_t)
    struct moycore_files *files; // a Lua run's files (moycore_files.h), or NULL
    struct moycore_files *pack;  // its cart's folder, read: its packed images, its scripts' text
    uint32_t    owner;           // its OWNER row (moycore_lua_owner), or 0
    uint32_t    proc;            // its process row's handle (the binding's), or 0
    uint32_t    own;             // an app's run: its process (moycore_lua_own), else 0
    moycore_mb_t mb;             // an app run's `moybyte` table (moycore_lua_own)
    uint8_t     mb_open;
    uint8_t     menu[2];         // rows of its own chosen on the pause card, one of a
                                 // match's players' each: its next tick's (moycore_lua_menu)
    uint8_t     backdrop;        // background(image): its drawing, before each _draw
    int32_t     bg_image;        // image_background(h): a compiled cart's, before each _draw
    int32_t     tree[2];         // its pages' digest and the match's ticks it is of, 0 none
    struct moycore_world *world; // a world cart's 2D event world (moycore_world.h), or NULL
    uint8_t     stepped;         // this tick's step of it is done, or held by a page (moycore_lua_step)
    uint16_t    gen;             // its run's number, which its handle carries
    uint8_t     gc_gen;          // the collector is generational
    uint32_t    gc_left;         // KB its heap held after the last whole collect
    uint8_t     slot;            // its index, 0 .. MOYCORE_RUNS - 1
    size_t      sram_live;       // its VM's bytes in internal SRAM (THE BOUND)
    size_t      sram_cap;        // ...and the most it may hold there
    moy_code_uses_t code;        // the code area's extents its VM points into,
                                 // given back once it has closed (moy_code_uses.h)
} moycore_run;

// The current row, NULL before the first ask; moycore_RUN reads it.
extern moycore_run *moycore_run_row;
moycore_run *moycore_run_first(void);
static inline moycore_run *moycore_row(void)
{
    return moycore_run_row != NULL ? moycore_run_row : moycore_run_first();
}
#define moycore_RUN (*moycore_row())

// A row for a new run, made current: the current one when it holds no run,
// else a free one. NULL when MOYCORE_RUNS are open, or with no memory.
moycore_run *moycore_run_new(void);
// `r` made the current row, its console the one libmoy's callbacks read.
void moycore_run_use(moycore_run *r);
// Row `slot`, or NULL where none is made.
moycore_run *moycore_run_at(int slot);
// A row's run as a handle (its number and slot, never 0), and the row a
// handle names while that run holds it, else NULL: a binding's name for a run.
uint32_t moycore_run_handle(const moycore_run *r);
moycore_run *moycore_run_of(uint32_t h);
// The rows holding a run (open, a VM or a compiled session).
int moycore_run_count(void);
// After a row's run has closed: the row zeroed, and a row past the first
// given back. The first row is current again when `r` was.
void moycore_run_end(moycore_run *r);
// The Lua heap of row `r` in bytes (Lua's own count, exact), 0 for none.
size_t moycore_run_heap(const moycore_run *r);

// What the profilers do around a load and a frame: the binding's table
// (modmoycore.c), constant, so it costs no RAM. A frame's three hooks share
// `s`, four words on the frame's stack.
typedef struct {
    void (*load_begin)(lua_State *L);   // before the first chunk
    void (*load_end)(lua_State *L);     // after the last, before _init
    void (*frame_begin)(uint32_t *s);   // before _update
    void (*frame_mid)(uint32_t *s);     // between _update and _draw
    void (*frame_end)(int drew, uint32_t *s);   // after the frame, when it raised nothing
} moycore_lua_hooks_t;

extern const moycore_lua_hooks_t moycore_lua_hooks;

// The VM opened over moycore_RUN.c, whose console the caller has built: 0, or
// -1 with the reason in `err`. `app` is the app's run (native/moy_app/
// moy_app_run.h), which the state copies and holds its role names over, or
// NULL for a run with none (a game). `rom[0..nrom)` are the images
// (native/moy_lua/lua/lrom.h) of the installed chunks the run will load, in
// its load order: the state holds each that holds, so those chunks' functions
// stay whole in flash (moycore_lua_exec_fixed).
struct moy_app_run;
#define MOYCORE_LUA_ROM 4                   // images a run holds: lrom.h's LUAI_MAXROM
int moycore_lua_open(const struct moy_app_run *app, const void *const *rom, int nrom,
                     char *err, size_t n);
// The tier's one sandbox: moycore_sandbox.h, a file of its own so the
// service path compiles without this header.
#include "moycore_sandbox.h"
// An app run's `moybyte` table (moycore_moybyte.h), its wakes and calls
// process `pid`'s, its console calls through the global `__moybyte_call`
// (verb, args) the binding registered, which it takes: 0, or -1 with `err`.
// Its wakes are served as each of the run's frames starts (moycore_lua_tick,
// moycore_mb_serve), before its _update.
int moycore_lua_own(uint32_t pid, char *err, size_t n);

// The run's 2D event world opened (moycore_world.h), after the preludes and
// before the cart: `cfg` is the actors' and the events' caps, the wall flag,
// whether the view is from the side, whether bounds are given, and they (x,
// y, w, h). 0, or -1 with why: a build without native/moy_world has none.
// The run's ticks step it and its close gives it back.
#define MOYCORE_WORLD_CFG 9
int moycore_lua_world2d(const int *cfg, char *err, size_t n);
// This tick's step of the run's world, once: its pages take it inside their own
// tick (uitree_game.lua), or hold it (`run` 0), and moycore_lua_tick takes the
// one nobody did. 0, or -1 with why.
int moycore_lua_step(int run, char *err, size_t n);
// The world's digest alone (moy_world_digest), 0 with none.
uint32_t moycore_lua_world2d_digest(void);
// The run's global `fn` called with the values of `json` (len bytes, a JSON
// array), protected: 0, or -1 with `err` (the window's events).
int moycore_lua_call(const char *fn, const char *json, size_t len, char *err, size_t n);
// One chunk, as TEXT only (a binary chunk can reach outside the VM): 0, or -1
// with Lua's message in `err`.
int moycore_lua_exec(const char *src, size_t len, const char *name, char *err, size_t n);
// The same over a chunk whose text `read` hands Lua's parser a piece at a time.
int moycore_lua_exec_from(lua_Reader read, void *ud, const char *name, char *err, size_t n);
// The same over the cart's script `file` in its folder `dir`, read out of the
// folder a piece at a time as the parser asks (moycore_files_read over the
// run's `pack`, the folder's own files, never a written copy): the script's
// text is never held whole.
int moycore_lua_exec_file(const char *dir, const char *file, const char *name, char *err,
                          size_t n);
// A BINARY chunk the release signed, from an installed Lua extent
// (native/moy_store/moy_code.h, moy_code_chunk): its image `rom` loaded
// where the state holds it (every function whole where the image lies), else
// the chunk in mode "bf", so each function's code stays where the chunk lies.
// Only that door reaches it.
int moycore_lua_exec_fixed(const char *chunk, size_t len, const void *rom, const char *name,
                           char *err, size_t n);
// A Lua cart's own scripts in its window's order (native/moy_play/moy_play.h,
// THE SCRIPTS): each installed chunk in place (moycore_lua_exec_fixed, its
// image where the state holds it), its extents kept for the run's state
// until it closes (the row's `code`), every other script out of `s`'s folder
// as the parser asks (moycore_lua_exec_file); main's chunk named "@cart",
// each other "@" and its file's name. 0, or -1 with `err`.
struct moy_play_scripts;
int moycore_lua_scripts(const struct moy_play_scripts *s, char *err, size_t n);
// The load's two brackets: begin before the cart's first chunk, finish after
// its last (it runs _layout with `layout`'s three words where `layout` is not
// NULL and the cart defines one, then _init, then settles the collector). 0,
// or -1 with `err`.
void moycore_lua_load_begin(void);
int moycore_lua_load_finish(const int32_t *layout, char *err, size_t n);
// A responsive app's _layout(w, h, fs) (docs/app_api_v1.md §3): 1 where the
// cart defines one and it returned, 0 where it defines none, -1 with `err`.
int moycore_lua_layout(int32_t w, int32_t h, int32_t fs, char *err, size_t n);
// One frame: _update, then _draw unless `draw` is 0. 0, or -1 with `err`.
int moycore_lua_tick(float dt, int draw, char *err, size_t n);
// Row `index` of run `r`'s own, chosen on the pause card: its next tick starts
// with the function its `menuitem` gave the row (moy_lua_menu).
void moycore_lua_menu(moycore_run *r, int index);
// The frame's halves are the console's: moycore_run_split.
// The VM closed and the pool given back. Safe with no VM.
void moycore_lua_close(void);
// A digest of the cart's world: every global that is data (numbers by their
// bits, strings, booleans, tables three deep), order-independent so table
// layout cannot move it; functions and userdata are not the world. 0 with
// no VM. The lockstep desync check's Lua half (native/moy_play/moy_match.h).
uint32_t moycore_lua_digest(void);
// The digest of the pages a game holds (uitree_game.lua's, uit_digest) a tick
// of a match left, once: 1 with the match's ticks it is of and the digest.
int moycore_lua_tree(int32_t out[2]);

// The runaway watch (native/moy_play/moy_play.h): from the watcher's task,
// make the open Lua run raise at its next instruction, `what` after its
// `chunk:N:` position; and, on the run's own task once the frame is over,
// take the hook off again. Both safe with no VM.
void moycore_lua_stuck(const char *what);
void moycore_lua_unstuck(void);

// One frame of the open run, whichever its runtime: the draw state reset,
// time()'s base stamped, then the Lua frame above or a compiled cart's two
// hooks on its engine's thread. 0, or -1 with the cart's error in `err`.
// Defined by the binding (modmoycore.c; a compiled cart's session is
// moycore_wasm.c's).
int moycore_frame(float dt, int draw, char *err, size_t n);

// The open compiled run's frame hand-off (libmoy/moy_wasm.h's `frame`), for
// the kernel's front (moy_play.c). moycore_wasm_take sets which layouts its
// blits leave in the cart's memory (MOYCORE_TAKE_565 blit565's words,
// MOYCORE_TAKE_PALETTE blit's indices); moycore_wasm_owed answers the frame
// owed, or NULL, a palette frame's colours in `*lut` (NULL for blit565's),
// and in `*kept` whether the canvas lacks the last frame shown, which the
// copy the board named holds; moycore_wasm_presented says the board showed
// the owed frame, `kept` its copy (NULL: the canvas holds it);
// moycore_wasm_settle writes the owed frame, or the kept one, into the
// canvas. Defined by the binding that runs compiled carts (moycore_wasm.c,
// the host's moyhost_wasm.c); weak where a build has none.
#define MOYCORE_TAKE_565 1
#define MOYCORE_TAKE_PALETTE 2
void moycore_wasm_take(int take);
const uint8_t *moycore_wasm_owed(const uint16_t **lut, bool *kept);
void moycore_wasm_presented(const uint8_t *kept);
void moycore_wasm_settle(void);

// The open run's frame is past the runaway watch's budget: from the
// watcher's task, end it -- a Lua run raises `what` at its next instruction
// (moycore_lua_stuck), a compiled cart is terminated and stops at its next
// import call. Defined by the binding, where the session is.
void moycore_stuck(const char *what);

// A paint image's .moyimg text, copied, for the run's image(name) (decoded
// at its first call, moycore_lua.c's __image_handle): 0, or -1 when the run
// holds its 256 or there is no memory. The run's close frees them.
int moycore_lua_image_put(const char *name, const char *text, size_t n);
// A paint image packed in the images.moypak of the cart in folder `dir`: its
// text is the `n` bytes at `at`, read from the file whenever the image is
// decoded and never held. 0, or -1 as above or when the folder will not open.
int moycore_lua_image_put_at(const char *name, const char *dir, uint32_t at, size_t n);

// The bytes of decoded indices past which a run's next decode first drops
// the images it drew least recently (moycore_lua.c's THE INDICES ARE A
// CACHE, an eighth of the board's PSRAM): set to `bytes` unless 0, and
// returned. moycore_lua_image_held is what the current run's hold.
size_t moycore_lua_image_cache(size_t bytes);
size_t moycore_lua_image_held(void);

// Layer `i`'s pixels and size, as the cart made it (its handle): 0, or -1
// for no such layer. What a harness reads a layer's drawing through.
int moycore_lua_layer(int i, moy_pixel **pix, int *w, int *h);

// The next run's OWNER row (native/moy_glass/moy_buf.h), set by the kernel's
// Player at its launch, which the run's row takes when it is made: the run's
// layer and image pixels are BUF rows on loan to it. 0 leaves them plain
// allocations.
void moycore_lua_owner(uint32_t owner);
// The OWNER row `owner` is ending and its loans go back: every run row it
// owns forgets its layer prediction first (moycore_layers_forget).
void moycore_lua_owner_ends(uint32_t owner);

// A scene's .moyscene text, copied, for the run's scene verbs
// (moycore_scene.h, and a compiled cart's below), in the order the cart's
// scenes are kept, the first the default active one: 0, or -1 past
// MOYCORE_SCENES or with no memory. Put again by name, it replaces. The run's
// close frees them (moycore_lua_close, which a compiled run's close calls too).
int moycore_lua_scene_put(const char *name, const char *text, size_t n);

// A compiled cart's paint images and scenes (moycore_wasm_ext.h): the run's
// own tables above, read as a Lua run's prelude reads them, with a name a
// pointer and its length.
//
//   moycore_image_find   image `name`'s handle, decoded at its first ask:
//                        above 0, 0 for no such image or not a picture, -1
//                        for no memory to decode it
//   moycore_image_pix    a handle's indices (w*h, row by row, an index past
//                        the palette transparent) and size, or NULL: decoded
//                        again when the cache dropped them, valid until the
//                        run's next decode
//   moycore_scene_rows   scene `name`'s actors (NULL: the active one) as
//                        MOYCORE_ACTOR-byte records at `out`, as many whole
//                        ones as `cap` holds; the scene's actor count, or -1
//                        for no such scene
//   moycore_scene_load   make `name` the active scene: its actor count, or
//                        -1 for no such scene, the active one unchanged
//   moycore_scene_name   the i-th scene's name (0 the default) into `dst`, at
//                        most `cap` bytes; its whole length, -1 past the last
//   moycore_scene_flags  the i-th actor's "flags" object of scene `name` (NULL:
//                        the active one) as its JSON text into `dst`, at most
//                        `cap` bytes; its whole length, 0 for none, -1 for no
//                        such scene or actor
//
//   moycore_scene_each   each row of scene `name` (NULL: the active one), its
//                        JSON object's span to fn(ctx, k, o, oe), which ends the
//                        walk by a non-zero answer; the rows seen, or -1 for no
//                        such scene
//   moycore_scene_record a row's record
//
// An actor's record: its tile, x, y and flip as four little-endian int32 (a
// number int() would refuse is 0), then its tag as Python's str() spells it,
// cut at MOYCORE_ACTOR_TAG - 1 bytes and NUL-padded.
#define MOYCORE_ACTOR 32
#define MOYCORE_ACTOR_TAG 16
int32_t moycore_image_find(const char *name, size_t n);
const uint8_t *moycore_image_pix(int32_t h, uint32_t *w, uint32_t *ht);
int32_t moycore_scene_rows(const char *name, size_t n, uint8_t *out, uint32_t cap);
int32_t moycore_scene_load(const char *name, size_t n);
int32_t moycore_scene_name(int32_t i, uint8_t *dst, uint32_t cap);
int32_t moycore_scene_flags(const char *name, size_t n, int32_t i, uint8_t *dst, uint32_t cap);
typedef int (*moycore_scene_row_fn)(void *ctx, int32_t k, const char *o, const char *oe);
int32_t moycore_scene_each(const char *name, size_t n, moycore_scene_row_fn fn, void *ctx);
void moycore_scene_record(const char *o, const char *oe, uint8_t *p);

// The p8 machine's buffers (65536 and 0x4300 bytes), or NULLs: no machine.
// The next moycore_lua_open's: its row holds them from then, so two runs at
// once are handed two pairs.
void moycore_lua_p8_memory(uint8_t *mem, uint8_t *rom);

// Run `r`'s machine's sheet bytes (0x0000-0x1fff, whose upper half doubles as
// map rows 32-63) packed again from its sheet, in memory and in its ROM
// snapshot. The machine seeds them when it opens (moy_p8_open), so a run
// whose own sheet is filled after that (modmoycore.c's sheet_file) calls this
// once it is, or it peeks, reloads and mgets a blank sheet.
void moycore_lua_p8_sheet(moycore_run *r);

// The collector: `mode` as lua_gc_mode() spells it (-1 read only, 0 stop,
// 1 restart, 2 incremental, 3 generational), armed for the next load and
// applied to the live VM.
void moycore_lua_gc_arm(int mode, int a, int b, int c);
int moycore_lua_gc_generational(void);
// A whole collect of the run's heap: the KB it holds after it.
int moycore_lua_settle(moycore_run *r);

// The allocator's meters (modmoycore.c's alloc_stats and sram_report).
typedef struct {
    size_t sram_live, psram_live, peak;
    uint32_t sram_denied;
    size_t pool_live, pool_cap;
    uint32_t pool_chunks;
    size_t sram_free_min;           // SIZE_MAX: nothing allocated this run
    uint8_t psram_fallback;
    size_t sram_floor;
} moycore_lua_meters_t;

void moycore_lua_meters(moycore_lua_meters_t *out);
// A run's two meters start again (the run's, read at its exit).
void moycore_lua_meters_reset(void);
// The internal-SRAM floor in bytes, clamped to [16, 256] KiB on a board with
// two regions; the compiled default where there is one region.
size_t moycore_lua_set_sram_floor(size_t bytes);
// THE BOUND: the internal SRAM the next run's VM may hold (moycore_lua.c),
// which its row takes; SIZE_MAX puts the default (MOYCORE_SRAM_CAP) back.
// The bytes the next run will be held to.
size_t moycore_lua_sram_cap_next(size_t bytes);
// Whether this tier has two regions to choose from (a board, or the host's
// simulated split armed by moycore_lua_sram_sim).
int moycore_lua_two_regions(void);
// The host's simulated internal region in bytes (0 disarms); what is armed.
size_t moycore_lua_sram_sim(size_t bytes);
// 0 when the pool's invariants hold, else README.md's negative code.
int moycore_lua_pool_check(void);

#endif // MOYCORE_LUA_H
