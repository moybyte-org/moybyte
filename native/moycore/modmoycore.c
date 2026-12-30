// moycore: the cart's whole frame in C (moycore plan stage 2).
//
// ONE upcall per frame: `run_begin()` builds a libmoy console over the buffers
// the console already owns, and `tick(dt)` runs the cart's _update and _draw
// end to end in C. (The per-verb upcall design it replaced left ~190ms GC
// sweeps from marshalling garbage -- do not reintroduce per-draw crossings.)
//
// THE ENGINE IS NOT WRITTEN HERE, AND THAT IS THE POINT. `libmoy/moy_lua.c` is
// moy-spec's own Lua binding: it registers all 38 SPEC.md verbs as C functions
// against a `moy_console`, and `moy.h` exports the loop
// (`moy_lua_open`/`init`/`update`/`draw`) with the error text crossing as a
// buffer. Re-implementing any of that here -- which is what "finish stage 1 by
// crossing cls, map, camera, clip and pal" would have meant -- would be a
// second C implementation of code that already exists upstream, which is the
// duplication this whole project exists to end. See the plan's 6.0.
//
// What this file IS, therefore, is the HOST half: the glue that says what a
// moybyte console is made of.
//
//   * The canvas is the DeviceCanvas framebuffer, not a copy. libmoy's canvas
//     takes a caller-owned `pix` and (on the RGB565 build) a caller-supplied
//     wire table, explicitly so the device's byte order stays out of the cart
//     contract -- so the cart draws straight into the buffer the compositor is
//     about to present.
// The console itself -- the snapshot, the queue, pmem, the config table and
// the tile flags, with libmoy's host callbacks -- is moycore_run.c, and the
// cart's Lua VM -- its allocator and pool, its open, load, frame and close --
// is moycore_lua.c; MicroPython touches neither. This file binds them to the
// buffers Python hands run_begin; its profilers (moycore_prof.c), the
// hardware performance counters (moycore_pmu.c) and the compiled cart
// (moycore_wasm.c) are files beside it, sharing modmoycore_int.h.
//
//   * Input, time and the pointer arrive through a SNAPSHOT the frame loop
//     refreshes before the tick, not through callbacks into Python. A cart
//     polling btn() 60 times a frame must not cost 60 crossings.
//   * Audio goes the other way, into a small command QUEUE the host drains
//     after the tick. sfx() from inside a cart is a two-int append, and the
//     Python side plays it when the frame is over -- same order, same frame.
//   * pmem lives in a C array with a dirty flag, which is the shape the device
//     already deferred it to (#66): RAM during play, persisted at boundaries.
//
// Verbs moybyte adds ON TOP of the spec -- layers/images, scenes,
// view() -- are not IMPLEMENTED here, and they do not need to be: they
// are REGISTERED here, as Lua globals backed by the same Python closures they
// always had (register() below). What a cart DRAWS into a layer is the one
// exception, and it is libmoy's verb table again, not a copy of it: a layer
// method retargets the console's canvas for one call (moycore_layers.h).
//
// That distinction is the whole design, and getting it wrong cost a rewrite:
// EVERY Lua cart runs here -- libmoy's table first, extra verbs on top as
// trampolines. A cart needing a Python-backed verb needs ONE engine that can
// hold one, never a second runtime (the first cut shipped two and the
// deletion commit records what that cost).

#include "modmoycore_int.h"
#include "moy_kmem.h"
#include "moycore_files.h"
#include "moycore_svc.h"
#include "modmoycore_svc.h"     // the service rows, and the app's run
#include "py/mperrno.h"
#include "py/objint.h"
#if MICROPY_PY_BUILTINS_FLOAT
#include "py/formatfloat.h"
#endif

// -- helpers -----------------------------------------------------------------

// The kernel's Player, where the image has it (weak: moycore stands alone).
#include "moy_json.h"
#if __has_include("moy_play.h")
#include "moy_play.h"
#define CORE_PLAY 1
#else
bool moy_play_lock_seed(uint32_t *seed);
typedef struct moy_play_scripts moy_play_scripts_t;
#define CORE_PLAY 0
#endif
#pragma weak moy_play_lock_seed

void *moycore_buf_w(mp_obj_t o, size_t *len)
{
    mp_buffer_info_t bi;
    mp_get_buffer_raise(o, &bi, MP_BUFFER_WRITE);
    if (len) *len = bi.len;
    return bi.buf;
}

void *moycore_buf_r(mp_obj_t o, size_t *len)
{
    mp_buffer_info_t bi;
    mp_get_buffer_raise(o, &bi, MP_BUFFER_READ);
    if (len) *len = bi.len;
    return bi.buf;
}

// -- the extension trampoline ------------------------------------------------
//
// Deliberately the SHAPE moy_lua already proved rather than a new idea: a
// Python callables list held against the gc, an upvalue carrying the index,
// and an nlr-protected call so a raising Python verb becomes a Lua error
// instead of unwinding through the VM. The marshalling is narrow on purpose --
// numbers, strings, booleans, nil, and tuples fanned out to multiple returns
// (touch() needs that) -- because objects have never crossed this boundary and
// the handle glue is how layers travel.

#define MOYCORE_MAX_ARGS 10

static char g_pyerr[192];

static bool call_py(mp_obj_t fn, size_t n, const mp_obj_t *args, mp_obj_t *ret)
{
    nlr_buf_t nlr;
    moy_loop_count(MOY_UPC_APP);
    if (nlr_push(&nlr) == 0) {
        *ret = mp_call_function_n_kw(fn, n, 0, args);
        nlr_pop();
        return true;
    }
    strcpy(g_pyerr, "console api error");
    nlr_buf_t nlr2;
    if (nlr_push(&nlr2) == 0) {
        vstr_t vstr;
        mp_print_t print;
        vstr_init_print(&vstr, 64, &print);
        mp_obj_print_helper(&print, MP_OBJ_FROM_PTR(nlr.ret_val), PRINT_EXC);
        size_t len = vstr.len < sizeof(g_pyerr) - 1 ? vstr.len : sizeof(g_pyerr) - 1;
        memcpy(g_pyerr, vstr.buf, len);
        g_pyerr[len] = 0;
        nlr_pop();
    }
    return false;
}

static mp_obj_t lua_to_mp(lua_State *L, int i)
{
    switch (lua_type(L, i)) {
    case LUA_TNIL:
        return mp_const_none;
    case LUA_TBOOLEAN:
        return lua_toboolean(L, i) ? mp_const_true : mp_const_false;
    case LUA_TNUMBER: {
        if (lua_isinteger(L, i)) {
            lua_Integer v = lua_tointeger(L, i);
            if ((lua_Integer)(mp_int_t)v == v) {
                return mp_obj_new_int((mp_int_t)v);   // #107: no heap box
            }
            return mp_obj_new_int_from_ll(v);
        }
        return mp_obj_new_float((mp_float_t)lua_tonumber(L, i));
    }
    case LUA_TSTRING: {
        size_t len = 0;
        const char *sp = lua_tolstring(L, i, &len);
        return mp_obj_new_str(sp, len);
    }
    default:
        luaL_error(L, "cannot pass a %s to the console api",
                   lua_typename(L, lua_type(L, i)));
        return mp_const_none;                          // unreachable
    }
}

static int push_mp_to_lua(lua_State *L, mp_obj_t v)
{
    if (v == mp_const_none) {
        return 0;
    }
    if (v == mp_const_true || v == mp_const_false) {
        lua_pushboolean(L, v == mp_const_true);
        return 1;
    }
    if (mp_obj_is_int(v)) {
        lua_pushinteger(L, (lua_Integer)mp_obj_get_int(v));
        return 1;
    }
    if (mp_obj_is_float(v)) {
        lua_pushnumber(L, (lua_Number)mp_obj_get_float(v));
        return 1;
    }
    if (mp_obj_is_str_or_bytes(v)) {
        size_t len = 0;
        const char *sp = mp_obj_str_get_data(v, &len);
        lua_pushlstring(L, sp, len);
        return 1;
    }
    if (mp_obj_is_type(v, &mp_type_tuple)) {           // touch() fans out
        size_t n = 0;
        mp_obj_t *items = NULL;
        mp_obj_tuple_get(v, &n, &items);
        if (n > MOYCORE_MAX_ARGS) n = MOYCORE_MAX_ARGS;
        for (size_t k = 0; k < n; k++) {
            push_mp_to_lua(L, items[k]);
        }
        return (int)n;
    }
    return luaL_error(L, "console api returned an unsupported value "
                         "(objects stay python-side; use the glue handles)");
}

// -- what a run keeps against the gc --------------------------------------------
//
// Each run row's Python objects (its registered callables, its layer restore
// state, its last view() answer, its p8 machine's buffers) live in one rooted
// list, KEEP_N entries a row, so the gc keeps them for exactly their run.
enum { KEEP_CALLS, KEEP_LR, KEEP_VIEW, KEEP_P8MEM, KEEP_P8ROM, KEEP_N };

static mp_obj_t *keep_items(void)
{
    mp_obj_t l = MP_STATE_VM(moycore_keep);
    if (l == MP_OBJ_NULL) return NULL;
    size_t n = 0;
    mp_obj_t *items = NULL;
    mp_obj_list_get(l, &n, &items);
    return items;
}

static mp_obj_t keep_get(int k)
{
    mp_obj_t *items = keep_items();
    mp_obj_t o = items ? items[RUN.slot * KEEP_N + k] : mp_const_none;
    return o == mp_const_none ? MP_OBJ_NULL : o;
}

// MP_OBJ_NULL clears, and allocates nothing (a close with no VM writes it).
static void keep_set(int k, mp_obj_t o)
{
    mp_obj_t *items = keep_items();
    if (items == NULL) {
        if (o == MP_OBJ_NULL) return;
        mp_obj_t l = mp_obj_new_list(MOYCORE_RUNS * KEEP_N, NULL);
        mp_obj_list_get(l, &(size_t){0}, &items);
        for (size_t i = 0; i < MOYCORE_RUNS * KEEP_N; i++) items[i] = mp_const_none;
        MP_STATE_VM(moycore_keep) = l;
    }
    items[RUN.slot * KEEP_N + k] = o == MP_OBJ_NULL ? mp_const_none : o;
}

static int l_tramp(lua_State *L)
{
    int n = lua_gettop(L);
    if (n > MOYCORE_MAX_ARGS) {
        return luaL_error(L, "console api: too many arguments");
    }
    int idx = (int)lua_tointeger(L, lua_upvalueindex(1));
    mp_obj_t args[MOYCORE_MAX_ARGS];
    for (int i = 0; i < n; i++) {
        args[i] = lua_to_mp(L, i + 1);
    }
    mp_obj_t fn = mp_obj_subscr(keep_get(KEEP_CALLS),
                                MP_OBJ_NEW_SMALL_INT(idx), MP_OBJ_SENTINEL);
    mp_obj_t ret = mp_const_none;
    if (!call_py(fn, (size_t)n, args, &ret)) {
        return luaL_error(L, "%s", g_pyerr);
    }
    return push_mp_to_lua(L, ret);
}

// -- the p8 machine and the shim's map walk: moycore_lua.c --------------------

// p8_memory(mem, rom) -- the machine's buffers (65536 and 0x4300 bytes,
// writable) for the next run_begin, which the run keeps against the gc; None
// gives it no machine.
static mp_obj_t mod_p8_memory(mp_obj_t mem_obj, mp_obj_t rom_obj)
{
    uint8_t *mem = NULL, *rom = NULL;
    moycore_lua_p8_memory(NULL, NULL);
    MP_STATE_VM(moycore_p8mem) = MP_OBJ_NULL;
    MP_STATE_VM(moycore_p8rom) = MP_OBJ_NULL;
    if (mem_obj != mp_const_none) {
        size_t n = 0;
        uint8_t *p = moycore_buf_w(mem_obj, &n);
        if (n < MOY_P8_MEM) mp_raise_ValueError(MP_ERROR_TEXT("p8_memory: mem < 65536"));
        mem = p;
        MP_STATE_VM(moycore_p8mem) = mem_obj;
    }
    if (rom_obj != mp_const_none) {
        size_t n = 0;
        uint8_t *p = moycore_buf_w(rom_obj, &n);
        if (n < MOY_P8_ROM) mp_raise_ValueError(MP_ERROR_TEXT("p8_memory: rom < 0x4300"));
        rom = p;
        MP_STATE_VM(moycore_p8rom) = rom_obj;
    }
    moycore_lua_p8_memory(mem, rom);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_p8_memory_obj, mod_p8_memory);

// register(name, callable) -- add a verb libmoy does not bind. Must be called
// AFTER run_begin (the VM and the spec table exist by then) and BEFORE the
// cart executes, because a cart captures its globals into locals at load.
static mp_obj_t mod_register(mp_obj_t name_obj, mp_obj_t fn)
{
    if (!RUN.L) mp_raise_msg(&mp_type_RuntimeError,
                                MP_ERROR_TEXT("moycore: no run"));
    mp_obj_t calls = keep_get(KEEP_CALLS);
    if (calls == MP_OBJ_NULL) {
        calls = mp_obj_new_list(0, NULL);
        keep_set(KEEP_CALLS, calls);
    }
    size_t n = 0;
    mp_obj_t *items = NULL;
    mp_obj_list_get(calls, &n, &items);
    mp_obj_list_append(calls, fn);
    lua_pushinteger(RUN.L, (lua_Integer)n);
    lua_pushcclosure(RUN.L, l_tramp, 1);
    lua_setglobal(RUN.L, mp_obj_str_get_str(name_obj));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_register_obj, mod_register);

// image_put(name, text) -- a paint image's .moyimg text for the run's
// image(name), copied into C (moycore_lua.h); the cart's layers and images
// are then the run's own, and __layer_new, the image spr and sspr and
// __image_handle never cross into Python. Before the load: a Lua run's, or
// a compiled run's (run_begin with vm=False) before wasm_open, for its
// moybyte.images imports (moycore_wasm_ext.h). `text` may instead be a
// packed image's reference (moy_carts.load: its folder, offset and
// length), which the run reads from the pack whenever it decodes it.
static mp_obj_t mod_image_put(mp_obj_t name_obj, mp_obj_t text_obj)
{
    size_t n = 0;
    int rc;
    if (!RUN.open) mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("moycore: no run"));
    if (mp_obj_is_type(text_obj, &mp_type_tuple)) {
        mp_obj_t *ref;
        mp_obj_get_array_fixed_n(text_obj, 3, &ref);
        rc = moycore_lua_image_put_at(mp_obj_str_get_str(name_obj), mp_obj_str_get_str(ref[0]),
                                      (uint32_t)mp_obj_get_int(ref[1]),
                                      (size_t)mp_obj_get_int(ref[2]));
    } else {
        const char *text = mp_obj_str_get_data(text_obj, &n);
        rc = moycore_lua_image_put(mp_obj_str_get_str(name_obj), text, n);
    }
    if (rc != 0) mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("moycore: image_put"));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_image_put_obj, mod_image_put);

// scene_put(name, text) -- a scene's .moyscene text for the run's scene verbs
// (moycore_scene.h): the scenes are parsed in C, so no scene row
// crosses into Python. Before the load, in the cart's scene order: a Lua
// run's, or a compiled run's before wasm_open, for its moybyte.scenes imports.
static mp_obj_t mod_scene_put(mp_obj_t name_obj, mp_obj_t text_obj)
{
    size_t n = 0;
    const char *text = mp_obj_str_get_data(text_obj, &n);
    if (!RUN.open) mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("moycore: no run"));
    if (moycore_lua_scene_put(mp_obj_str_get_str(name_obj), text, n) != 0)
        mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("moycore: scene_put"));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_scene_put_obj, mod_scene_put);

// layer_bind(buf, w, h) -- park a cart layer's RGB565 buffer for the prelude's
// make_layer, which builds its canvas next (moycore_layers.h). Called from the
// __layer_new trampoline, so the VM is mid-call: this touches no Lua state.
static mp_obj_t mod_layer_bind(mp_obj_t buf_obj, mp_obj_t w_obj, mp_obj_t h_obj)
{
    if (!RUN.L) mp_raise_msg(&mp_type_RuntimeError,
                                MP_ERROR_TEXT("moycore: no run"));
    size_t len = 0;
    void *pix = moycore_buf_w(buf_obj, &len);
    if (moycore_layers_park(&RUN.layers, pix, len, mp_obj_get_int(w_obj),
                            mp_obj_get_int(h_obj)) != 0)
        mp_raise_ValueError(MP_ERROR_TEXT("layer_bind: buffer too small"));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_layer_bind_obj, mod_layer_bind);

// The screen canvas's layer restore (moy_gfx's mg_lr_*), which a native
// draw_layer takes: its predicted copy is the canvas's, kicked by its
// sync_back, so the two lanes share one prediction.
static void layer_blit(void *st, moy_canvas *dst, const moy_canvas *src,
                       int cam_x, int cam_y, int edited)
{
    moy_gfx_k_layer_blit(st, (uint16_t *)dst->pix, (size_t)dst->w * (size_t)dst->h,
                         dst->w, dst->h, (const uint16_t *)src->pix,
                         (size_t)src->w * (size_t)src->h, src->w, src->h,
                         cam_x, cam_y, edited != 0);
}

static void layer_forget(void *st)
{
    moy_gfx_k_layer_forget(st);
}

static void layer_restore_drop(void)
{
    moycore_layers_forget(&RUN.layers);
    keep_set(KEEP_LR, MP_OBJ_NULL);
}

// layer_restore(state) -- draw_layer through the screen canvas's restore
// state (its `_lrs`), or None for libmoy's plain copy. After run_begin; the
// run's close forgets the prediction, whose layer the run frees.
static mp_obj_t mod_layer_restore(mp_obj_t st)
{
    if (!RUN.L) mp_raise_msg(&mp_type_RuntimeError,
                                MP_ERROR_TEXT("moycore: no run"));
    layer_restore_drop();
    if (st != mp_const_none) {
        size_t len = 0;
        void *p = moycore_buf_w(st, &len);
        if (len < moy_gfx_k_layer_size() || ((uintptr_t)p & 3u) != 0)
            mp_raise_ValueError(MP_ERROR_TEXT("layer_restore: not a restore state"));
        keep_set(KEEP_LR, st);
        RUN.layers.blit = layer_blit;
        RUN.layers.forget = layer_forget;
        RUN.layers.blit_state = p;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_layer_restore_obj, mod_layer_restore);

#if __has_include("moy_code.h")
#include "moy_code.h"
#else
bool moy_code_chunk(uint32_t at, const uint8_t **p, size_t *n, moy_code_uses_t *u);
int moy_code_image(uint32_t at, const uint32_t *after, int nafter, const void **img, moy_code_uses_t *u);
#endif
#pragma weak moy_code_chunk
#pragma weak moy_code_image
#pragma weak moy_code_uses_end

// An installed Lua extent's image of its chunk (lrom.h), NULL where it has
// none that holds.
static const void *chunk_image(uint32_t at, moy_code_uses_t *u)
{
    const void *img;
    return moy_code_image != NULL && moy_code_image(at, NULL, 0, &img, u) == 0   // MOY_CODE_IMAGE_OK
        ? img : NULL;
}

// A config value's text as lua_ext.cfg_blob spells it, into `buf` (`n`
// bytes): a boolean as 1/0, an integer in decimal, a float as "%.7g", a
// string as it is. Its length, with `*p` where it lies; -1 for no value (a
// list, a dict, None).
static int cfg_text(mp_obj_t v, char *buf, size_t n, const char **p)
{
    *p = buf;
    if (v == mp_const_true || v == mp_const_false) {
        buf[0] = v == mp_const_true ? '1' : '0';
        return 1;
    }
    if (mp_obj_is_int(v)) {
        char *b = buf;
        size_t bn = n, len = 0;
        *p = mp_obj_int_formatted(&b, &bn, &len, v, 10, NULL, '\0', '\0');
        return (int)len;
    }
#if MICROPY_PY_BUILTINS_FLOAT
    if (mp_obj_is_float(v)) {
        return mp_format_float(mp_obj_get_float(v), buf, n, 'g', 7, '\0');
    }
#endif
    if (mp_obj_is_str(v)) {
        size_t len;
        *p = mp_obj_str_get_data(v, &len);
        return (int)len;
    }
    return -1;
}

// The run's config table made from config dict `cfg` in C, as cfg_blob
// makes it from the same dict, so a launch allocates nothing on the Python
// heap for it (#320): its pairs in the dict's order (the table is read by
// key), a key that is no string skipped. 0, or -1 with no room.
static int cfg_put(moycore_run_t *c, mp_obj_t cfg)
{
    mp_map_t *m = mp_obj_dict_get_map(cfg);
    char num[40];
    const char *t;
    size_t total = 0;
    for (size_t pass = 0; pass < 2; pass++) {
        char *out = NULL;
        if (pass == 1) {
            if (total == 0)
                return moycore_run_set_cfg(c, NULL, 0);
            out = moy_kalloc(total, MOY_LIFE_BRIEF, MOY_KMEM_LIBC);
            if (out == NULL)
                return -1;
        }
        size_t at = 0;
        for (size_t i = 0; i < m->alloc; i++) {
            if (!mp_map_slot_is_filled(m, i) || !mp_obj_is_str(m->table[i].key))
                continue;
            int vn = cfg_text(m->table[i].value, num, sizeof num, &t);
            if (vn < 0)
                continue;
            size_t kn;
            const char *k = mp_obj_str_get_data(m->table[i].key, &kn);
            if (out != NULL) {
                memcpy(out + at, k, kn);
                out[at + kn] = 0;
                memcpy(out + at + kn + 1, t, (size_t)vn);
                out[at + kn + 1 + (size_t)vn] = 0;
            }
            at += kn + 1 + (size_t)vn + 1;
        }
        if (pass == 0) {
            total = at;
        } else {
            int rc = moycore_run_set_cfg(c, out, at);
            moy_kfree(out);
            return rc;
        }
    }
    return 0;
}

// -- the module surface ------------------------------------------------------

// run_begin(fb, w, h, wire, sheet_pix, map_cells, map_w, map_h,
//           snap, audio_q, pmem_bytes, cfg, flags, vm, app, cart)
//
// `sheet_pix` is the caller's sheet, None for none, or SHEET_OWN: a blank
// sheet of the run's own, out of the caller's heap, which sheet_file fills
// from the cart's file and the caller's replaces once it has one
// (sheet_adopt). `map_cells` is the caller's map, None for none, or
// WORLD_OWN: the run reads its map, tile flags and scenes from the cart's
// folder `cart` itself (moycore_files.h, THE RUN'S WORLD), and `flags` is
// passed over. A run with a folder reads its pmem there too, and
// `pmem_bytes` (a harness's cells, for a run with none) is passed over.
// Builds the console and opens the VM with libmoy's verb table -- and STOPS.
// `app` is the app's run, moy_app's `run()` (moycore_app_run), whose role
// names the Lua state opens, or None for a run with none. `cart` is None or
// the cart's folder, whose scripts the run's load() takes as moy_play's
// scripts give them (moy_play.h, THE SCRIPTS): resolved here, before the state
// is made, which holds the images of those installed in the code area
// (lrom.h), so each of those chunks loads with its functions whole in flash.
// `vm` False builds the console alone, for a compiled cart: wasm_open() then
// hands it to the engine instead of a Lua state (its `cart` names the folder
// its world is read from, and no script).
// The cart is loaded by load() afterwards, because between the two the host
// registers its extension verbs, and a cart captures its globals into locals
// as it executes. Doing both here left no window for that, which is how the
// first version ended up needing a second runtime for carts using layers.
//
// Everything is a buffer the console already owns: the framebuffer the
// compositor presents, the sheet and tilemap the project holds, the snapshot
// and queue the loop refreshes. Nothing is copied and nothing is allocated
// here except the VM.

// The scripts the begun run's load() takes (moy_play_scripts), in the
// kernel's PSRAM from run_begin until load or close: NULL for a run whose
// scripts its caller hands load() itself.
static moy_play_scripts_t *s_scripts;

static void scripts_drop(void)
{
    moy_kfree(s_scripts);
    s_scripts = NULL;
}

static mp_obj_t mod_run_begin(size_t n_args, const mp_obj_t *a)
{
    const struct moy_app_run *app = moycore_app_run(a[14]);
    const void *rom[MOYCORE_LUA_ROM];
    int nrom = 0;
    moy_code_uses_t code = { .n = 0 };
    scripts_drop();
    const char *dir = a[15] != mp_const_none ? mp_obj_str_get_str(a[15]) : NULL;
    if (dir != NULL && !CORE_PLAY)
        mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("moycore: this image runs no cart"));
    if (dir != NULL && mp_obj_is_true(a[13])) {
#if CORE_PLAY
        s_scripts = moy_kalloc(sizeof *s_scripts, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
        if (s_scripts == NULL)
            mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("moycore: no room for the cart's scripts"));
        char why[64];
        if (moy_play_scripts(dir, s_scripts, why, sizeof why) < 0) {
            scripts_drop();
            mp_raise_msg_varg(&mp_type_RuntimeError, MP_ERROR_TEXT("%s"), why);
        }
        for (int i = 0; i < s_scripts->n && nrom < MOYCORE_LUA_ROM; i++) {
            const void *img = s_scripts->at[i] != 0u ? chunk_image(s_scripts->at[i], &code) : NULL;
            if (img != NULL) rom[nrom++] = img;
        }
#endif
    }
    int vm = mp_obj_is_true(a[13]);
    if (moycore_run_new() == NULL) {
        if (moy_code_uses_end != NULL) moy_code_uses_end(&code);
        mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("moycore: every run row is held"));
    }
    RUN.code = code;            // the images its state holds from its making
    for (int k = 0; k < KEEP_N; k++) keep_set(k, MP_OBJ_NULL);   // may name a reset heap
    keep_set(KEEP_P8MEM, MP_STATE_VM(moycore_p8mem));
    keep_set(KEEP_P8ROM, MP_STATE_VM(moycore_p8rom));
    // #211's two meters belong to the RUN, so they start here and survive
    // close() -- the report is read at the exit boundary, after the VM is gone.
    moycore_lua_meters_reset();

    size_t fblen = 0;
    moy_pixel *fb = (moy_pixel *)moycore_buf_w(a[0], &fblen);
    int w = mp_obj_get_int(a[1]), h = mp_obj_get_int(a[2]);
    if (w <= 0 || h <= 0 || fblen < (size_t)w * (size_t)h * sizeof(moy_pixel))
        mp_raise_ValueError(MP_ERROR_TEXT("run_begin: framebuffer too small"));
    moy_canvas_init(&RUN.c.canvas, fb, w, h);
#ifdef MOY_PIXEL_RGB565
    if (a[3] != mp_const_none) {
        size_t wlen = 0;
        const uint16_t *wire = (const uint16_t *)moycore_buf_r(a[3], &wlen);
        if (wlen < MOY_PALETTE * 2)
            mp_raise_ValueError(MP_ERROR_TEXT("run_begin: wire table too small"));
        moy_canvas_wire(&RUN.c.canvas, wire);
    }
#endif

    if (a[4] != mp_const_none && !mp_obj_is_int(a[4])) {
        size_t slen = 0;
        RUN.c.sheet.pix = (uint8_t *)moycore_buf_r(a[4], &slen);
        if (slen < (size_t)MOY_SHEET_W * MOY_SHEET_H)
            mp_raise_ValueError(MP_ERROR_TEXT("run_begin: sheet too small"));
    }
    int world = mp_obj_is_int(a[5]);
    if (world && dir == NULL)
        mp_raise_ValueError(MP_ERROR_TEXT("run_begin: WORLD_OWN wants the cart's folder"));
    if (a[5] != mp_const_none && !world) {
        size_t mlen = 0;
        RUN.c.map.cells = (uint8_t *)moycore_buf_r(a[5], &mlen);
        RUN.c.map.w = mp_obj_get_int(a[6]);
        RUN.c.map.h = mp_obj_get_int(a[7]);
        if (RUN.c.map.w < 0 || RUN.c.map.h < 0
            || (size_t)RUN.c.map.w * (size_t)RUN.c.map.h > mlen)
            mp_raise_ValueError(MP_ERROR_TEXT("run_begin: map too small"));
    }

    size_t snlen = 0;
    RUN.c.snap = (int32_t *)moycore_buf_w(a[8], &snlen);
    if (snlen < SNAP_LEN * sizeof(int32_t))
        mp_raise_ValueError(MP_ERROR_TEXT("run_begin: snapshot too small"));
    size_t aqlen = 0;
    int32_t *aq = (int32_t *)moycore_buf_w(a[9], &aqlen);
    if (aqlen / sizeof(int32_t) < 1 + AQ_SLOTS)
        mp_raise_ValueError(MP_ERROR_TEXT("run_begin: audio queue too small"));
    moycore_run_open(&RUN.c, RUN.c.snap, aq, (int)(aqlen / sizeof(int32_t)));

    if (a[10] != mp_const_none && dir == NULL) {  // a harness's pmem image, 256 int32
        size_t plen = 0;
        const int32_t *p = (const int32_t *)moycore_buf_r(a[10], &plen);
        size_t n = plen / sizeof(int32_t);
        if (n > 256) n = 256;
        moycore_run_pmem_load(&RUN.c, p, (int)n);
    }
    // The config table, copied: "key\0value\0" pairs (lua_ext.cfg_blob),
    // or a config dict encoded into them here (cfg_put).
    if (a[11] != mp_const_none) {
        int rc;
        if (mp_obj_is_type(a[11], &mp_type_dict)) {
            rc = cfg_put(&RUN.c, a[11]);
        } else {
            size_t clen = 0;
            const char *blob = (const char *)moycore_buf_r(a[11], &clen);
            rc = moycore_run_set_cfg(&RUN.c, blob, clen);
        }
        if (rc != 0)
            mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("moycore: no room for the config"));
    }

    // SPEC.md 3.5 tile flags, COPIED rather than borrowed -- the one buffer
    // here that is not the caller's. The sheet, the map and the framebuffer
    // are Python-owned and handed over for the life of the run because they
    // are large and live in PSRAM; this is 512 bytes, it is written from C
    // (fset, the p8 shim's __moy_map_flags, a poke to 0x3000) and it must
    // survive a caller that passes a plain immutable `bytes`. A short blob
    // leaves the rest zero, exactly as a short flags.moyflags does.
    memset(RUN.c.flags, 0, sizeof(RUN.c.flags));
    if (a[12] != mp_const_none) {
        size_t flen = 0;
        const uint8_t *fp = moycore_buf_r(a[12], &flen);
        if (flen > sizeof(RUN.c.flags)) flen = sizeof(RUN.c.flags);
        memcpy(RUN.c.flags, fp, flen);
    }
    if (dir != NULL && moycore_files_world(&RUN.c, dir, world) != 0)
        mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("run_begin: no memory for the map"));

    RUN.c.con.sheet  = RUN.c.sheet.pix ? &RUN.c.sheet : NULL;
    if (mp_obj_is_int(a[4]) && moycore_run_blank_sheet(&RUN.c) != 0) {   // SHEET_OWN
        mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("run_begin: no memory for a sheet"));
    }
    RUN.c.con.map    = RUN.c.map.cells ? &RUN.c.map : NULL;
    // SEED IT. libmoy's rnd is xorshift32 over con->rng and treats 0 as "use
    // the golden-ratio constant" -- correct, deterministic, and therefore the
    // SAME sequence on every run of every cart. moy_lua never showed this
    // because its prelude shadowed rnd with Lua's math.random, which Lua 5.4
    // seeds per state; moving a cart to moycore made sakura's petals fall the
    // same way twice. SPEC.md 9 fixes rnd's range and explicitly not its
    // sequence (no conformance scene may call it), so the seed is a host
    // quality choice and this is the quality we want.
    RUN.c.con.rng    = (uint32_t)mp_hal_ticks_us();
    if (RUN.c.con.rng == 0) RUN.c.con.rng = 1;
    // ...unless a lockstep match is live: then both consoles' _init draw from
    // the match's seed (native/moy_play/moy_match.h).
    uint32_t lock_seed;
    if (moy_play_lock_seed != NULL && moy_play_lock_seed(&lock_seed)) {
        RUN.c.con.rng = lock_seed;
    }

    mp_obj_t hnd = MP_OBJ_NEW_SMALL_INT(moycore_run_handle(&RUN));
    if (!vm) {
        // A compiled cart: the console and nothing on it until wasm_open().
        RUN.open = 1;
        return hnd;
    }
    char err[64];
    if (moycore_lua_open(app, rom, nrom, err, sizeof(err)) != 0) {
        moy_kfree(RUN.c.sheet_own);          // the run never opened: its own sheet goes
        RUN.c.sheet_own = NULL;
        mp_raise_msg_varg(RUN.L == NULL ? &mp_type_MemoryError : &mp_type_RuntimeError,
                          MP_ERROR_TEXT("%s"), err);
    }
    moycore_prof_on = 0;               // a new VM: the old wrappers went with the old one
    moycore_prof_n = 0;
    moycore_lprof_forget();              // ...and the old one's hook died with it
    RUN.open = 1;
    if (world && moycore_files_scenes(dir) != 0) {
        scripts_drop();
        moycore_close_c();
        mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("moycore: no room for the scenes"));
    }
    return hnd;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_run_begin_obj, 16, 16, mod_run_begin);

// Run one chunk. Shared by exec() and load(); the only difference between them
// is whether _init follows.
//
// TEXT ONLY ("t"). Lua does not verify precompiled bytecode, and a crafted
// binary chunk can read and write outside the VM -- on a board, the firmware's
// own memory. SPEC.md 4.1 bans load/loadstring/dofile for that reason; a
// cart's source arriving here is the one door those bans do not cover. A chunk
// that opens with ESC, as every binary one does, fails with Lua's own load
// error (moycore_lua_exec). runtime/host/moyhost_lua.c's hl_exec is the host's
// twin of this call. An INT src is the exception, and the only one: an
// installed Lua extent's offset, whose chunk the release signed and the area's
// writer verified (native/moy_store/moy_code.h), loaded with its code in place.
//
// A `bytes` src is that text raw-deflated, with a window of at most
// MOYCORE_Z_WINDOW bytes (tools/uitree_lua_freeze.py's): Lua's parser takes
// it as it inflates, a piece at a time, so the text is never whole in RAM and
// is held to the same "t" as any other. runtime/host/lua_binding.py's
// _chunk_text is the host's twin.
//
// A (folder, file) src is a script left in its folder (the launch's lean
// load; a cart's own are THE SCRIPTS, moy_play.h, which load takes from the
// folder run_begin was given, moycore_lua_scripts): read out of the folder
// a piece at a time as the parser asks (moycore_lua_exec_file), held to the
// same "t". moyhost_lua.c's hl_load takes it as a file and its folder.
#if MICROPY_PY_DEFLATE
#include "lib/uzlib/uzlib.h"
#define MOYCORE_Z_WINDOW 4096
typedef struct {
    uzlib_uncomp_t d;
    int st;
    unsigned char piece[512];
    unsigned char window[MOYCORE_Z_WINDOW];
} zchunk_t;

static const char *zchunk_read(lua_State *L, void *ud, size_t *size)
{
    zchunk_t *z = ud;
    *size = 0;
    while (*size == 0 && z->st == UZLIB_OK) {
        z->d.dest_start = z->d.dest = z->piece;
        z->d.dest_limit = z->piece + sizeof z->piece;
        z->st = uzlib_uncompress(&z->d);
        if (z->st < 0 || z->d.eof) {
            luaL_error(L, "a deflated chunk that does not inflate");
        }
        *size = (size_t)(z->d.dest - z->piece);
    }
    return *size ? (const char *)z->piece : NULL;
}
#endif

static mp_obj_t run_chunk(mp_obj_t src_obj, mp_obj_t name_obj)
{
    if (mp_obj_is_int(src_obj)) {
        // An installed Lua extent's offset: the release's signed chunk, the
        // one binary this door takes (moycore_lua_exec_fixed).
        const uint8_t *chunk;
        size_t len;
        char err[192];
        if (moy_code_chunk == NULL
            || !moy_code_chunk((uint32_t)mp_obj_get_int(src_obj), &chunk, &len, &RUN.code)) {
            return mp_obj_new_str("moycore: no installed chunk there", 33);
        }
        if (moycore_lua_exec_fixed((const char *)chunk, len,
                                   chunk_image((uint32_t)mp_obj_get_int(src_obj), &RUN.code),
                                   mp_obj_str_get_str(name_obj), err, sizeof(err)) != 0) {
            return mp_obj_new_str(err, strlen(err));
        }
        return mp_const_none;
    }
    const char *name = mp_obj_str_get_str(name_obj);
    char err[192];
    int rc;
    if (mp_obj_is_type(src_obj, &mp_type_tuple)) {
        // (folder, file): the cart's script, read out of its folder as Lua
        // parses it (moycore_lua_exec_file), its text never on this heap.
        size_t nt = 0;
        mp_obj_t *t = NULL;
        mp_obj_get_array(src_obj, &nt, &t);
        if (nt != 2)
            mp_raise_ValueError(MP_ERROR_TEXT("moycore: a script in a folder is (folder, file)"));
        if (moycore_lua_exec_file(mp_obj_str_get_str(t[0]), mp_obj_str_get_str(t[1]), name,
                                  err, sizeof(err)) != 0) {
            return mp_obj_new_str(err, strlen(err));
        }
        return mp_const_none;
    }
    size_t srclen = 0;
    const char *src = mp_obj_str_get_data(src_obj, &srclen);
    if (mp_obj_is_type(src_obj, &mp_type_bytes)) {
        #if MICROPY_PY_DEFLATE
        zchunk_t *z = m_new_maybe(zchunk_t, 1);
        if (z == NULL) {
            return mp_obj_new_str("moycore: no memory to inflate a chunk", 37);
        }
        uzlib_uncompress_init(&z->d, z->window, sizeof z->window);
        z->d.source = (const unsigned char *)src;
        z->d.source_limit = (const unsigned char *)src + srclen;
        z->d.source_read_cb = NULL;
        z->st = UZLIB_OK;
        rc = moycore_lua_exec_from(zchunk_read, z, name, err, sizeof(err));
        m_del(zchunk_t, z, 1);
        #else
        return mp_obj_new_str("moycore: no inflater", 20);
        #endif
    } else {
        rc = moycore_lua_exec(src, srclen, name, err, sizeof(err));
    }
    if (rc != 0) {
        return mp_obj_new_str(err, strlen(err));
    }
    return mp_const_none;
}

// exec(src, chunkname) -> None, or the error text. A chunk that is NOT the
// cart: the glue PRELUDE, whose Lua-side wrappers are how object-valued verbs
// reach a cart at all.
//
// They cannot be register()ed, and that is a property of the boundary rather
// than a gap here: a registered verb marshals numbers, strings, booleans, nil
// and tuples, so `make_layer` -- which returns a Layer OBJECT -- comes back as
// "unsupported value" and the whole cart falls back to the trampoline runtime.
// moy_lua has always solved this the same way (int-handle registries plus Lua
// wrappers that hide them), so moycore runs the SAME prelude rather than
// growing an object marshaller. The placement verbs of #85/#109 took that
// route too (#214) and needed nothing here: a scene crosses as one STRING,
// which push_mp_to_lua already carried. Hence a chunk verb: the prelude has to
// execute after register() and before the cart, which is exactly the window
// load() closes.
static mp_obj_t mod_exec(mp_obj_t src_obj, mp_obj_t name_obj)
{
    if (!RUN.L) mp_raise_msg(&mp_type_RuntimeError,
                                MP_ERROR_TEXT("moycore: no run"));
    return run_chunk(src_obj, name_obj);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_exec_obj, mod_exec);

// own(pid) -> None, or the error text: an app run's `moybyte` table
// (moycore_moybyte.h), its wakes process `pid`'s, its console calls through
// the `__moybyte_call` registered before it, its wakes served as each of
// the run's frames starts (moycore_lua_tick). call(fn, args)
// -> None, or the error text: the run's global `fn` called with the values
// of `args`, a JSON array (the window's events).
static mp_obj_t mod_own(mp_obj_t pid)
{
    char err[192];
    if (moycore_lua_own((uint32_t)mp_obj_get_int(pid), err, sizeof(err)) != 0) {
        return mp_obj_new_str(err, strlen(err));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_own_obj, mod_own);

// world2d((actors, events, solid, side, bounds)) -> None, or the error text: the
// run's 2D event world (moycore_world.h), its settings world2d.settings' (`bounds`
// None or (x, y, w, h)). world2d_digest() is its digest alone, 0 with none.
static mp_obj_t mod_world2d(mp_obj_t settings)
{
    mp_obj_t *v, *b;
    int cfg[MOYCORE_WORLD_CFG] = { 0 };
    char err[192];
    mp_obj_get_array_fixed_n(settings, 5, &v);
    for (int i = 0; i < 3; i++) cfg[i] = mp_obj_get_int(v[i]);
    cfg[3] = mp_obj_is_true(v[3]);
    if (v[4] != mp_const_none) {
        cfg[4] = 1;
        mp_obj_get_array_fixed_n(v[4], 4, &b);
        for (int i = 0; i < 4; i++) cfg[5 + i] = mp_obj_get_int(b[i]);
    }
    if (moycore_lua_world2d(cfg, err, sizeof(err)) != 0) {
        return mp_obj_new_str(err, strlen(err));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_world2d_obj, mod_world2d);

static mp_obj_t mod_world2d_digest(void)
{
    return mp_obj_new_int_from_uint(moycore_lua_world2d_digest());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_world2d_digest_obj, mod_world2d_digest);

static mp_obj_t mod_call(mp_obj_t fn, mp_obj_t args)
{
    size_t n = 0;
    const char *json = mp_obj_str_get_data(args, &n);
    char err[192];
    if (moycore_lua_call(mp_obj_str_get_str(fn), json, n, err, sizeof(err)) != 0) {
        return mp_obj_new_str(err, strlen(err));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_call_obj, mod_call);

// menu_rows() -> [(index, label)], the run's `menuitem` rows; menu(index):
// one of the run's own rows chosen on the pause card, its next tick's to hear
// (moycore_lua_menu).
static mp_obj_t mod_menu_rows(void)
{
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (int i = 1; RUN.L != NULL && i <= MOY_MENU_ROWS; i++) {
        const char *label = moy_lua_menu_label(RUN.L, i);
        if (label != NULL) {
            // bytes: a cart's label is any (Player.menu_rows cuts and decodes it)
            mp_obj_t row[2] = { MP_OBJ_NEW_SMALL_INT(i),
                                mp_obj_new_bytes((const byte *)label, strlen(label)) };
            mp_obj_list_append(out, mp_obj_new_tuple(2, row));
        }
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_menu_rows_obj, mod_menu_rows);

static mp_obj_t mod_menu(mp_obj_t index)
{
    moycore_lua_menu(&RUN, mp_obj_get_int(index));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_menu_obj, mod_menu);


// load(chunks, layout=None) -> None, or the error text. `chunks` is None or a
// sequence of (src, chunkname) pairs run first, each src a text, a deflated
// chunk (bytes), an installed extent's offset, or a (folder, file) pair whose
// script is read out of the folder as it parses (run_chunk): the UI tree's
// layer ahead of a cart that declares it, or the whole of a run with no
// folder. Then the cart's own scripts where run_begin was given its folder
// (moy_play.h, THE SCRIPTS), in the order SPEC.md 4's `sources` gives: each
// installed chunk in place, every other script read out of the folder as
// Lua parses it, main's named "@cart". Call AFTER any register()s and any
// exec()s. `layout`, a responsive
// app's (w, h, fs), is what its `_layout` hears before `_init`
// (moycore_lua_load_finish).
//
// A LIST rather than one chunk, and the list has to be run HERE rather than
// through exec(), because two things bracket the cart and a caller doing it by
// hand puts one of them on the wrong side. The verb profiler arms before the
// FIRST chunk: a p8 shim resolves and captures its verbs as its own chunk runs
// (`spr = __moy_p8_spr or spr`), so wrapping after it leaves every draw call
// the cart makes going to the unwrapped original -- which is silent, and
// `verbs` is the only meter that sees this tier at all.
static mp_obj_t mod_load(size_t n_args, const mp_obj_t *args)
{
    mp_obj_t chunks_obj = args[0];
    if (!RUN.L) mp_raise_msg(&mp_type_RuntimeError,
                                MP_ERROR_TEXT("moycore: no run"));
    int32_t lay[3];
    const int32_t *layout = NULL;
    if (n_args > 1 && args[1] != mp_const_none) {
        size_t nl = 0;
        mp_obj_t *l = NULL;
        mp_obj_get_array(args[1], &nl, &l);
        if (nl != 3)
            mp_raise_ValueError(MP_ERROR_TEXT("moycore: load's layout is (w, h, fs)"));
        for (int i = 0; i < 3; i++) lay[i] = (int32_t)mp_obj_get_int(l[i]);
        layout = lay;
    }
    size_t nchunks = 0;
    mp_obj_t *chunks = NULL;
    if (chunks_obj != mp_const_none) mp_obj_get_array(chunks_obj, &nchunks, &chunks);
    moycore_lua_load_begin();
    if (s_scripts == NULL && moy_proof_lost != NULL)
        moy_proof_lost(RUN.own);        // its text came from a caller, not its folder
    for (size_t i = 0; i < nchunks; i++) {
        size_t npair = 0;
        mp_obj_t *pair = NULL;
        mp_obj_get_array(chunks[i], &npair, &pair);
        if (npair != 2)
            mp_raise_ValueError(MP_ERROR_TEXT("moycore: load wants (src, name) pairs"));
        mp_obj_t err_obj = run_chunk(pair[0], pair[1]);
        if (err_obj != mp_const_none) {
            scripts_drop();
            return err_obj;
        }
    }
    char err[192];
    if (s_scripts != NULL) {
        int rc = moycore_lua_scripts(s_scripts, err, sizeof(err));
        scripts_drop();
        if (rc != 0) return mp_obj_new_str(err, strlen(err));
    }
    // _init, then the collector settled (moycore_lua_load_finish).
    if (moycore_lua_load_finish(layout, err, sizeof(err)) != 0)
        return mp_obj_new_str(err, strlen(err));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_load_obj, 1, 2, mod_load);

// layout(w, h, fs) -> True, False, or the error text: the current run's
// `_layout` called (a Lua cart's global, a compiled cart's export) where it
// defines one, False where it defines none. A responsive app's surface
// changed (docs/app_api_v1.md §3); its first call is load's or wasm_open's.
static mp_obj_t mod_layout(mp_obj_t w, mp_obj_t h, mp_obj_t fs)
{
    char err[192];
    int rc;
    int32_t a = (int32_t)mp_obj_get_int(w), b = (int32_t)mp_obj_get_int(h);
    int32_t c = (int32_t)mp_obj_get_int(fs);
#if MOYCORE_WASM
    if (RUN.wasm) rc = moycore_wasm_layout(a, b, c, err, sizeof(err));
    else
#endif
    if (RUN.L) rc = moycore_lua_layout(a, b, c, err, sizeof(err));
    else return mp_const_false;
    if (rc < 0) return mp_obj_new_str(err, strlen(err));
    return mp_obj_new_bool(rc > 0);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_layout_obj, mod_layout);

// gc() -> the VM's heap in KB after a FULL collect, or None with no run.
//
// A DIAGNOSTIC and a test verb, not a frame-loop one: a full collect is the
// stop-the-world kind, and a running cart's churn is what the generational
// collector load() installs is there for. It exists because `collectgarbage`
// is one of the names SPEC.md 4.1 takes AWAY from a cart, so nothing else can
// ask the VM to settle -- which is exactly what tests/test_moycore_pool.py has
// to do to see a burst's garbage die and its chunks go back.
//
// gc(kb): the same where the heap is `kb` past what the last such collect or
// the load left, else None: what an app at rest is asked (MoycoreRun.tidy).
static mp_obj_t mod_gc(size_t n, const mp_obj_t *args)
{
    if (!RUN.L) return mp_const_none;
    int kb = lua_gc(RUN.L, LUA_GCCOUNT);
    if (n > 0 && kb < (int)RUN.gc_left + mp_obj_get_int(args[0])) return mp_const_none;
    return mp_obj_new_int(moycore_lua_settle(moycore_run_row));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_gc_obj, 0, 1, mod_gc);

// The profilers around a frame and a load (moycore_lua.h's hooks): the Lua
// sampler's clock re-bases per FRAME, or the gap from the last sample of one
// frame to the first of the next -- the whole of the host's Python frame,
// flush included -- is charged to whichever cart function happened to be
// running when the tick ended; the counters bracket the cart's OWN halves and
// nothing else, and a frame that errors out is not counted at all -- half a
// tick would move the ratio without being a tick.
// `s`: the counters at _update's start (cycles, events), then at its end.
static void hk_frame_begin(uint32_t *s)
{
    if (moycore_lp_on) moycore_lp_t0 = PROF_NOW();
    if (moycore_pm_on) moycore_pm_read(&s[0], &s[1]);
}

static void hk_frame_mid(uint32_t *s)
{
    if (moycore_pm_on) moycore_pm_read(&s[2], &s[3]);
}

static void hk_frame_end(int drew, uint32_t *s)
{
    if (moycore_pm_on) {
        uint32_t pc2 = 0, pe2 = 0;
        moycore_pm_read(&pc2, &pe2);
        moycore_pm_cyc[PM_UPD]  += (uint64_t)(uint32_t)(s[2] - s[0]);
        moycore_pm_evt[PM_UPD]  += (uint64_t)(uint32_t)(s[3] - s[1]);
        if (drew) {
            moycore_pm_cyc[PM_DRAW] += (uint64_t)(uint32_t)(pc2 - s[2]);
            moycore_pm_evt[PM_DRAW] += (uint64_t)(uint32_t)(pe2 - s[3]);
        }
        moycore_pm_frames++;
    }
    moycore_prof_frames++;
    moycore_lp_frames++;
}

// The verb profiler arms before the FIRST chunk: a p8 shim resolves and
// captures its verbs as its own chunk runs (`spr = __moy_p8_spr or spr`), so
// wrapping after it leaves every draw call the cart makes going to the
// unwrapped original. The Lua profiler arms AFTER the chunks, for the opposite
// reason: it captures nothing at load, but its shim pin reads the shim's own
// `_draw`, which does not exist until the chunk that defines it has run.
static void hk_load_begin(lua_State *L)
{
    if (moycore_prof_arm) moycore_prof_install(L);
}

static void hk_load_end(lua_State *L)
{
    if (moycore_lp_arm)
        moycore_lprof_install(L, moycore_lp_arm_iv, moycore_lp_arm_lo, moycore_lp_arm_hi);
}

const moycore_lua_hooks_t moycore_lua_hooks = {
    hk_load_begin, hk_load_end, hk_frame_begin, hk_frame_mid, hk_frame_end,
};

// tick(dt[, draw]) -> None on a clean frame, else the error text.
//
// The whole frame: reset the per-frame draw state (SPEC.md's rule that draw
// state must not leak between frames or from host UI into a cart), then
// _update and -- unless `draw` is false -- _draw. A logic-only tick is the
// Player's scheduler (#217) skipping _draw on a tick its divisor does not
// draw, which SPEC.md 5 sanctions; TICK_DRAW in the module table is how the
// glue knows this build takes the flag. The caller refreshed the snapshot
// before calling and plays the audio queue after -- the kernel's Player
// (moy_play.c), which calls moycore_frame itself, or the glue's own _update.

void moycore_stuck(const char *what)
{
    if (RUN.L) {
        moycore_lua_stuck(what);
        return;
    }
#if MOYCORE_WASM
    if (RUN.wasm) moy_wasm_session_terminate();
#endif
}

int moycore_frame(float dt, int draw, char *err, size_t n)
{
    moy_reset_state(&RUN.c.canvas);
    moycore_run_tick_begin();   // h_time_ms counts from here
    moycore_run_tick_dt(dt);
    int rc;
    if (!RUN.L) {
        // A compiled cart: its two hooks on the engine's thread.
#if MOYCORE_WASM
        rc = moycore_wasm_tick_c(dt, draw, err, n) != 0 ? -1 : 0;
#else
        (void)dt; (void)draw; (void)err; (void)n;
        rc = 0;
#endif
    } else {
        rc = moycore_lua_tick(dt, draw, err, n);
    }
    moycore_run_pmem_tick(&RUN.c);     // the frame's end: the run's save, when one is due
    return rc;
}

static mp_obj_t mod_tick(size_t n_args, const mp_obj_t *args)
{
    if (!RUN.open) mp_raise_msg(&mp_type_RuntimeError,
                                MP_ERROR_TEXT("moycore: no run"));
    char err[192];
    int draw = n_args < 2 || mp_obj_is_true(args[1]);
    if (moycore_frame((float)mp_obj_get_float(args[0]), draw, err, sizeof(err)) != 0)
        return mp_obj_new_str(err, strlen(err));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_tick_obj, 1, 2, mod_tick);

// tick_split(out=None) -> (update_us, draw_us) for the last tick: the halves
// the loop's own clock cannot see, because it times `update()` and `draw()`
// and moycore runs BOTH inside update() -- every per-cart number this project
// has recorded since #67 is a logic/render pair, and the lump against them
// reads as a doubling of logic that never happened. Microseconds,
// not the loop's milliseconds: a cart frame this project cares about is
// single-digit ms and a 1ms tick would quantise the split into uselessness.
// Given `out` -- two int32 slots, an array("i") -- it writes the pair there and
// returns `out`: the Player asks after every tick, and a tuple an ask is
// garbage on every frame of every Lua and compiled cart.
static mp_obj_t mod_tick_split(size_t n_args, const mp_obj_t *args)
{
    if (n_args > 0 && args[0] != mp_const_none) {
        size_t len = 0;
        int32_t *o = (int32_t *)moycore_buf_w(args[0], &len);
        if (len < 2 * sizeof(int32_t))
            mp_raise_ValueError(MP_ERROR_TEXT("tick_split: needs two int32 slots"));
        moycore_run_split((uint32_t *)&o[0], (uint32_t *)&o[1]);
        return args[0];
    }
    uint32_t us[2];
    moycore_run_split(&us[0], &us[1]);
    mp_obj_t t[2];
    t[0] = mp_obj_new_int((mp_int_t)us[0]);
    t[1] = mp_obj_new_int((mp_int_t)us[1]);
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_tick_split_obj, 0, 1, mod_tick_split);

// pmem_image(out) -> dirty flag: the run's cells, for a reader (a test, the
// dev channel's `pmem`); the run saves them itself (pmem_to, pmem_flush).
static mp_obj_t mod_pmem_image(mp_obj_t out)
{
    size_t len = 0;
    int32_t *p = (int32_t *)moycore_buf_w(out, &len);
    size_t n = len / sizeof(int32_t);
    if (n > 256) n = 256;
    return mp_obj_new_bool(moycore_run_pmem_image(&RUN.c, p, (int)n));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_pmem_image_obj, mod_pmem_image);

// pmem_to(path) -> whether the run now saves its pmem at `path` while it
// plays (moycore_run_pmem_to); "" or None: never.
static mp_obj_t mod_pmem_to(mp_obj_t path)
{
    return mp_obj_new_bool(moycore_run_pmem_to(
        &RUN.c, path == mp_const_none ? NULL : mp_obj_str_get_str(path)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_pmem_to_obj, mod_pmem_to);

// pmem_flush() -> 0, or the save's error: the run's pmem saved now where it
// moved, and the save waited out (moycore_run_pmem_flush): exit, pause, a crash.
static mp_obj_t mod_pmem_flush(void)
{
    return MP_OBJ_NEW_SMALL_INT(RUN.open ? moycore_run_pmem_flush(&RUN.c) : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_pmem_flush_obj, mod_pmem_flush);

// lua_files(path, writable) -> whether the store opened: the current Lua
// run's files (moycore_files.h), the cart's folder and its "writable"
// entries NUL-joined (None for none). Its close unbinds them.
static mp_obj_t mod_lua_files(mp_obj_t path, mp_obj_t writable)
{
    size_t n = 0;
    const char *w = writable == mp_const_none ? NULL : mp_obj_str_get_data(writable, &n);
    return mp_obj_new_bool(moycore_lua_files(mp_obj_str_get_str(path), w, n) == 0);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_lua_files_obj, mod_lua_files);

// CartFiles(path, writable): a Python cart's files (moycore_files.h), the
// cart's folder and its "writable" entries NUL-joined (None for none);
// OSError when the store cannot be opened. read(name, offset, n) -> bytes
// (n < 0: all of it), write(path, data) and erase(path) -> SPEC.md 9.1's
// answers, list(prefix) -> the paths, close().
typedef struct {
    mp_obj_base_t base;
    struct moycore_files *s;
} cartfiles_obj_t;

static mp_obj_t cartfiles_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw,
                                   const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 2, 2, false);
    size_t n = 0;
    const char *w = args[1] == mp_const_none ? NULL : mp_obj_str_get_data(args[1], &n);
    struct moycore_files *s = moycore_files_open(mp_obj_str_get_str(args[0]), w, n);
    if (s == NULL) {
        mp_raise_OSError(MP_EIO);
    }
    cartfiles_obj_t *o = mp_obj_malloc(cartfiles_obj_t, type);
    o->s = s;
    return MP_OBJ_FROM_PTR(o);
}

static mp_obj_t cartfiles_read(size_t n_args, const mp_obj_t *args) {
    cartfiles_obj_t *o = MP_OBJ_TO_PTR(args[0]);
    size_t nn;
    const char *name = mp_obj_str_get_data(args[1], &nn);
    mp_int_t off = mp_obj_get_int(args[2]);
    mp_int_t want = mp_obj_get_int(args[3]);
    if (off < 0 || want == 0) {
        return mp_const_empty_bytes;
    }
    int32_t have = moycore_files_read(o->s, name, nn, (uint32_t)off, NULL, 0);
    uint32_t len = have < 0 ? 0u : (uint32_t)have;
    if (want > 0 && (mp_uint_t)want < len) {
        len = (uint32_t)want;
    }
    if (len == 0u) {
        return mp_const_empty_bytes;
    }
    vstr_t v;
    vstr_init_len(&v, len);
    int32_t got = moycore_files_read(o->s, name, nn, (uint32_t)off, (uint8_t *)v.buf, len);
    v.len = got < 0 ? 0u : ((uint32_t)got < len ? (uint32_t)got : len);
    return mp_obj_new_bytes_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(cartfiles_read_obj, 4, 4, cartfiles_read);

static mp_obj_t cartfiles_write(mp_obj_t self, mp_obj_t path, mp_obj_t data) {
    cartfiles_obj_t *o = MP_OBJ_TO_PTR(self);
    size_t pn;
    const char *p = mp_obj_str_get_data(path, &pn);
    mp_buffer_info_t b;
    mp_get_buffer_raise(data, &b, MP_BUFFER_READ);
    if (b.len > MOY_FILE_WRITE_MAX) {
        return MP_OBJ_NEW_SMALL_INT(moycore_files_write(o->s, p, pn, NULL, MOY_FILE_WRITE_MAX + 1u));
    }
    return MP_OBJ_NEW_SMALL_INT(moycore_files_write(o->s, p, pn, b.buf, (uint32_t)b.len));
}
static MP_DEFINE_CONST_FUN_OBJ_3(cartfiles_write_obj, cartfiles_write);

static mp_obj_t cartfiles_erase(mp_obj_t self, mp_obj_t path) {
    cartfiles_obj_t *o = MP_OBJ_TO_PTR(self);
    size_t pn;
    const char *p = mp_obj_str_get_data(path, &pn);
    return MP_OBJ_NEW_SMALL_INT(moycore_files_erase(o->s, p, pn));
}
static MP_DEFINE_CONST_FUN_OBJ_2(cartfiles_erase_obj, cartfiles_erase);

static mp_obj_t cartfiles_list(mp_obj_t self, mp_obj_t prefix) {
    cartfiles_obj_t *o = MP_OBJ_TO_PTR(self);
    size_t pn;
    const char *p = mp_obj_str_get_data(prefix, &pn);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    uint8_t name[MOY_FILE_NAME_MAX + 1];
    for (uint32_t i = 0; i < (uint32_t)INT32_MAX; i++) {
        int32_t r = moycore_files_list(o->s, p, pn, i, name, sizeof name);
        if (r < 0) {
            break;
        }
        if ((uint32_t)r <= sizeof name) {
            mp_obj_list_append(out, mp_obj_new_str((const char *)name, (size_t)r));
        }
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_2(cartfiles_list_obj, cartfiles_list);

static mp_obj_t cartfiles_close(mp_obj_t self) {
    cartfiles_obj_t *o = MP_OBJ_TO_PTR(self);
    moycore_files_close(o->s);
    o->s = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(cartfiles_close_obj, cartfiles_close);

static const mp_rom_map_elem_t cartfiles_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_read),  MP_ROM_PTR(&cartfiles_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&cartfiles_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_erase), MP_ROM_PTR(&cartfiles_erase_obj) },
    { MP_ROM_QSTR(MP_QSTR_list),  MP_ROM_PTR(&cartfiles_list_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&cartfiles_close_obj) },
};
static MP_DEFINE_CONST_DICT(cartfiles_locals, cartfiles_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    cartfiles_type, MP_QSTR_CartFiles, MP_TYPE_FLAG_NONE,
    make_new, cartfiles_make_new,
    locals_dict, &cartfiles_locals
    );

// flag_xor(n, mask) -- an Editor flag edit reaching the running cart: tile
// n's flag byte in the run's own table flips `mask`'s bits, so what the
// cart's fset wrote to the other bits stays.
static mp_obj_t mod_flag_xor(mp_obj_t n_obj, mp_obj_t mask_obj)
{
    if (RUN.open)
        moycore_run_flag_xor(&RUN.c, mp_obj_get_int(n_obj), mp_obj_get_int(mask_obj));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_flag_xor_obj, mod_flag_xor);

// retarget(fb) -- the double/triple-buffered tiers swap the framebuffer under
// the canvas every frame, exactly as DeviceCanvas.sync_back does.
static mp_obj_t mod_retarget(mp_obj_t fb_obj)
{
    if (!RUN.open) return mp_const_none;
    size_t len = 0;
    moy_pixel *fb = (moy_pixel *)moycore_buf_w(fb_obj, &len);
    if (len < (size_t)RUN.c.canvas.w * (size_t)RUN.c.canvas.h * sizeof(moy_pixel))
        mp_raise_ValueError(MP_ERROR_TEXT("retarget: framebuffer too small"));
    RUN.c.canvas.pix = fb;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_retarget_obj, mod_retarget);

// The run closed, from C: what close() does, which a run the kernel opened
// with no VM (moycore_wasm_open_c) ends with too. Writes the module's root
// pointers to nothing, which with no VM is the zeroed root section's value.
void moycore_close_c(void)
{
#if MOYCORE_WASM
    moycore_wasm_end();                  // the session first: it draws on the console
#endif
    layer_restore_drop();        // the prediction names a layer the close frees
    moycore_lua_close();         // the VM, then the pool it held
    RUN.open = 0;
    moycore_prof_on = 0;               // the wrappers died with the VM
    moycore_prof_n = 0;
    moycore_lprof_forget();              // the hook went with it; the table is ours
    moycore_run_close(&RUN.c);
    for (int k = 0; k < KEEP_N; k++) keep_set(k, MP_OBJ_NULL);   // un-root: the gc may reclaim
    moycore_run_end(&RUN);
}

static mp_obj_t mod_close(void)
{
    scripts_drop();
    moycore_close_c();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_close_obj, mod_close);

uint32_t moycore_exts_of(const char *v, const char *v_end)
{
    static const char *const names[] = { MOYCORE_EXT_NAMES };
    uint32_t mask = 0;
    moy_json_iter_t it;
    const char *k, *ke, *e, *ee;
    if (v == NULL || moy_json_kind(v, v_end) != MOY_JSON_ARR) return 0;
    moy_json_iter(&it, v, v_end);
    while (moy_json_next(&it, &k, &ke, &e, &ee)) {
        if (moy_json_kind(e, ee) != MOY_JSON_STR) continue;
        for (uint32_t i = 0; i < sizeof(names) / sizeof(names[0]); i++)
            if (moy_json_str_is(e, ee, names[i], strlen(names[i]))) mask |= 1u << i;
    }
    return mask;
}

// A compiled cart's run opened from C, with no VM (docs/history/kernel_cartpath_2026-10.md
// section 5.2, the load after the stop): run_begin's console over the
// caller's buffers, then the cart's module on the engine (moycore_wasm_cart)
// -- the same two steps the binding takes, every buffer the caller's for the
// run's life. 0, or non-zero with the refusal or the trap in `err` (the run
// is then open: moycore_close_c closes it). A run already open, or no engine in the build, refuses.
int moycore_wasm_open_c(const moycore_open_c_t *o, char *err, size_t n)
{
#if MOYCORE_WASM
    if (moycore_run_new() == NULL) {
        snprintf(err, n, "moycore: every run row is held");
        return 1;
    }
    moycore_lua_meters_reset();
    moy_canvas_init(&RUN.c.canvas, (moy_pixel *)o->fb, o->w, o->h);
#ifdef MOY_PIXEL_RGB565
    if (o->wire != NULL) moy_canvas_wire(&RUN.c.canvas, o->wire);
#endif
    RUN.c.snap = o->snap;
    moycore_run_open(&RUN.c, o->snap, o->aq, o->aq_cap);
    if (o->cfg != NULL && moycore_run_set_cfg(&RUN.c, o->cfg, o->cfg_len) != 0) {
        snprintf(err, n, "out of memory: no room for the config");
        moycore_run_close(&RUN.c);
        return 1;
    }
    RUN.c.con.sheet = NULL;
    RUN.c.con.map = NULL;
    // Its world from its folder: nothing of a console holds it (moycore_files.h).
    if (moycore_files_world(&RUN.c, o->dir, 1) != 0) {
        snprintf(err, n, "out of memory: no room for the map");
        moycore_run_close(&RUN.c);
        return 1;
    }
    RUN.c.con.rng = (uint32_t)mp_hal_ticks_us();
    if (RUN.c.con.rng == 0) RUN.c.con.rng = 1;
    uint32_t lock_seed;
    if (moy_play_lock_seed != NULL && moy_play_lock_seed(&lock_seed)) {
        RUN.c.con.rng = lock_seed;
    }
    RUN.open = 1;
    int cause;
    return moycore_wasm_cart(o, &cause, err, n);
#else
    (void)o;
    snprintf(err, n, "moycore: this build has no wasm engine");
    return 1;
#endif
}

// The VM is going (native/moy_kernel's soft reset, a VM stop's included): a
// run still open closes with it, while its objects are still the VM's. The
// Lua services are the kernel's to end (moycore_svc_vm_stop).
void moycore_vm_stop(void)
{
    for (int i = 0; i < MOYCORE_RUNS; i++) {
        moycore_run *r = moycore_run_at(i);
        if (r == NULL || !r->open) continue;
        moycore_run_use(r);
        moycore_close_c();
    }
    MP_STATE_VM(moycore_keep) = MP_OBJ_NULL;    // the list is the heap going
}

// get_global_len(name) -- a table global's length (Lua's #t), or None: the
// size of a cart's world, the cheapest true thing to ask about a table.
static mp_obj_t mod_get_global_len(mp_obj_t name_obj)
{
    if (!RUN.L) return mp_const_none;
    lua_getglobal(RUN.L, mp_obj_str_get_str(name_obj));
    mp_obj_t out = mp_const_none;
    if (lua_type(RUN.L, -1) == LUA_TTABLE)
        out = mp_obj_new_int((mp_int_t)lua_rawlen(RUN.L, -1));
    lua_pop(RUN.L, 1);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_get_global_len_obj, mod_get_global_len);

// get_global(name) -- read a cart global. The parity suites compare a Lua
// cart's state against its Python twin's, which needs a way in; libmoy's
// binding owns the VM but not the host's curiosity about it.
static mp_obj_t mod_get_global(mp_obj_t name_obj)
{
    if (!RUN.L) return mp_const_none;
    lua_getglobal(RUN.L, mp_obj_str_get_str(name_obj));
    mp_obj_t out = mp_const_none;
    switch (lua_type(RUN.L, -1)) {
    case LUA_TBOOLEAN:
        out = lua_toboolean(RUN.L, -1) ? mp_const_true : mp_const_false;
        break;
    case LUA_TNUMBER:
        if (lua_isinteger(RUN.L, -1))
            out = mp_obj_new_int((mp_int_t)lua_tointeger(RUN.L, -1));
        else
            out = mp_obj_new_float((mp_float_t)lua_tonumber(RUN.L, -1));
        break;
    case LUA_TSTRING: {
        size_t len = 0;
        const char *sp = lua_tolstring(RUN.L, -1, &len);
        out = mp_obj_new_str(sp, len);
        break;
    }
    default:
        break;                       // tables/functions stay Lua-side
    }
    lua_pop(RUN.L, 1);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_get_global_obj, mod_get_global);

// view() -> (w, h) as the cart last declared it, or None.
//
// SPEC.md 6 made view a core verb that RECORDS on the console whether or not
// the host takes a callback, which means the host can read it after the tick
// instead of being called during one. So moybyte's view() costs zero crossings
// now: libmoy answers the cart, the console reads the answer here, and the WM
// composites accordingly. That is the whole shape the spec's host interface was
// built for, and it only became available because the verb moved into core.
//
// The console asks after every tick, so the answer is the SAME tuple for as
// long as the declaration stands (moycore_view, dropped by run_begin) and a new
// one only when the cart changes it: a caller holding the last answer sees a
// change as a different object with different values, and no change costs no
// allocation.
static mp_obj_t mod_view(void)
{
    if (!RUN.open || RUN.c.con.view_w <= 0) return mp_const_none;
    mp_obj_t last = keep_get(KEEP_VIEW);
    if (last != MP_OBJ_NULL) {
        mp_obj_tuple_t *lt = MP_OBJ_TO_PTR(last);
        if (MP_OBJ_SMALL_INT_VALUE(lt->items[0]) == RUN.c.con.view_w
            && MP_OBJ_SMALL_INT_VALUE(lt->items[1]) == RUN.c.con.view_h) {
            return last;
        }
    }
    mp_obj_t t[2];
    t[0] = MP_OBJ_NEW_SMALL_INT(RUN.c.con.view_w);
    t[1] = MP_OBJ_NEW_SMALL_INT(RUN.c.con.view_h);
    last = mp_obj_new_tuple(2, t);
    keep_set(KEEP_VIEW, last);
    return last;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_view_obj, mod_view);

static mp_obj_t mod_active(void) { return mp_obj_new_bool(RUN.open); }
static MP_DEFINE_CONST_FUN_OBJ_0(mod_active_obj, mod_active);

// use(h) -- the run run_begin answered `h` made current, so every call after
// acts on it: True, or False when no run holds `h` any more.
static mp_obj_t mod_use(mp_obj_t h_obj)
{
    moycore_run *r = moycore_run_of((uint32_t)mp_obj_get_int(h_obj));
    if (r == NULL) return mp_const_false;
    moycore_run_use(r);
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_use_obj, mod_use);

// runs() -- how many runs are open at once.
static mp_obj_t mod_runs(void) { return MP_OBJ_NEW_SMALL_INT(moycore_run_count()); }
static MP_DEFINE_CONST_FUN_OBJ_0(mod_runs_obj, mod_runs);

// sheet_adopt(h, pix) -> bool: run `h` draws on the caller's sheet `pix` from
// now, what it drew into its own (run_begin's SHEET_OWN) copied in first;
// False for a run with none of its own (it keeps what it has).
static mp_obj_t mod_sheet_adopt(mp_obj_t h_obj, mp_obj_t pix_obj)
{
    moycore_run *r = moycore_run_of((uint32_t)mp_obj_get_int(h_obj));
    if (r == NULL) return mp_const_false;
    size_t n = 0;
    uint8_t *pix = (uint8_t *)moycore_buf_w(pix_obj, &n);
    return mp_obj_new_bool(moycore_run_adopt_sheet(&r->c, pix, n) == 0);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_sheet_adopt_obj, mod_sheet_adopt);

// sheet_file(h, path) -> bool: run `h`'s own sheet (run_begin's SHEET_OWN)
// decoded from the cart's .moygfx file at `path` (moycore_files_sheet), so
// neither the text nor the pixels pass through the Python heap, and its p8
// machine's sheet bytes packed again from it (moycore_lua_p8_sheet); False
// for a run with no sheet of its own or a file that does not read.
static mp_obj_t mod_sheet_file(mp_obj_t h_obj, mp_obj_t path)
{
    moycore_run *r = moycore_run_of((uint32_t)mp_obj_get_int(h_obj));
    if (r == NULL || r->c.sheet_own == NULL) return mp_const_false;
    if (moycore_files_sheet(mp_obj_str_get_str(path), r->c.sheet_own,
                            (size_t)MOY_SHEET_W * MOY_SHEET_H) < 0) {
        return mp_const_false;
    }
    moycore_lua_p8_sheet(r);
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_sheet_file_obj, mod_sheet_file);

// sheet_read(pix, path) -> rows: the cart's .moygfx file at `path` decoded
// into `pix`, a sheet of the caller's (moycore_files_sheet), so a Python
// cart's or the Editor's sheet is built with neither the text nor its parse
// on the Python heap; -1 for a file that does not read (`pix` as it was).
static mp_obj_t mod_sheet_read(mp_obj_t pix_obj, mp_obj_t path)
{
    size_t n;
    uint8_t *pix = (uint8_t *)moycore_buf_w(pix_obj, &n);
    return MP_OBJ_NEW_SMALL_INT(moycore_files_sheet(mp_obj_str_get_str(path), pix, n));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_sheet_read_obj, mod_sheet_read);

// flags_read(flags, dir) -> bool: the tile flags of the cart in folder `dir`
// decoded into `flags`, a table of the caller's (moycore_files_flags), so a
// Python cart's or the Editor's is built with neither the text nor its parse
// on the Python heap; False for no file (`flags` all zero).
static mp_obj_t mod_flags_read(mp_obj_t flags_obj, mp_obj_t dir)
{
    size_t n;
    uint8_t *flags = (uint8_t *)moycore_buf_w(flags_obj, &n);
    return mp_obj_new_bool(moycore_files_flags(mp_obj_str_get_str(dir), flags, n));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_flags_read_obj, mod_flags_read);

// heap(h) -- run `h`'s Lua heap in bytes, Lua's own count; None for no run
// or one with no VM.
static mp_obj_t mod_heap(mp_obj_t h_obj)
{
    moycore_run *r = moycore_run_of((uint32_t)mp_obj_get_int(h_obj));
    if (r == NULL || r->L == NULL) return mp_const_none;
    return mp_obj_new_int_from_uint(moycore_run_heap(r));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_heap_obj, mod_heap);

// set_sram_floor(kb) -> the effective kb. Clamped [16, 256]; returns the
// compiled default unchanged on a build with no region to choose between, so
// callers can set it unconditionally. The desk's spine sets DESK_SRAM_FLOOR
// (board.toml's [lua] desk_floor_kib; None where a board states none) once
// the boot-time internal claims (flush bounce, poller, audio reserve) have
// been taken.
static mp_obj_t mod_set_sram_floor(mp_obj_t kb_obj)
{
    mp_int_t kb = mp_obj_get_int(kb_obj);
    size_t b = moycore_lua_set_sram_floor(kb < 0 ? 0 : (size_t)kb * 1024);
    return mp_obj_new_int((mp_int_t)(b / 1024));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_set_sram_floor_obj, mod_set_sram_floor);

// sram_cap_next(kb) -> the kb the next run's VM may hold in internal SRAM
// (moycore_lua.c, THE BOUND), which its run_begin takes; None puts the
// default back. The glue asks 0 for an app's run.
static mp_obj_t mod_sram_cap_next(mp_obj_t kb_obj)
{
    size_t b = SIZE_MAX;
    if (kb_obj != mp_const_none) {
        mp_int_t kb = mp_obj_get_int(kb_obj);
        b = kb < 0 ? 0 : (size_t)kb * 1024;
    }
    return mp_obj_new_int((mp_int_t)(moycore_lua_sram_cap_next(b) / 1024));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_sram_cap_next_obj, mod_sram_cap_next);

// alloc_stats() -> (sram_live, psram_live, peak, sram_denied,
//                   pool_live, pool_cap, pool_chunks)
//
// The first four say whether the SRAM-first policy took: how the cart's heap
// actually SPLIT, its high-water mark, and how many allocations the floor
// pushed to PSRAM. They count the bytes LUA ASKED FOR, pool blocks included --
// a pool block is charged to region 1 because chunks are PSRAM-only.
//
// The last three are the pool itself, and they are separate rather than folded
// in because they measure a different thing: pool_live is the CLASS bytes of
// the live blocks (so it rounds each request up to its class), pool_cap is the
// usable bytes across every chunk, and their difference is the pool's slack --
// free lists, the un-carved tail of the current chunk, and the <=255 bytes each
// earlier chunk abandoned. So the PSRAM the VM actually holds is
// (psram_live - pool_live) + pool_cap, and psram_live alone would understate it.
//
// Live counters, not a sample -- read them while a cart runs. All seven read
// zero after close(), which is the leak check tests/test_moycore_pool.py makes.
//
// Off-board there is one region and mc_region calls it region 1, so sram_live
// and sram_denied are always 0 there; the tuple is not None, because the
// desktop MicroPython is where the pool's accounting is actually tested.
static mp_obj_t mod_alloc_stats(void)
{
    moycore_lua_meters_t m;
    moycore_lua_meters(&m);
    mp_obj_t items[7];
    items[0] = mp_obj_new_int((mp_int_t)m.sram_live);
    items[1] = mp_obj_new_int((mp_int_t)m.psram_live);
    items[2] = mp_obj_new_int((mp_int_t)m.peak);
    items[3] = mp_obj_new_int((mp_int_t)m.sram_denied);
    items[4] = mp_obj_new_int((mp_int_t)m.pool_live);
    items[5] = mp_obj_new_int((mp_int_t)m.pool_cap);
    items[6] = mp_obj_new_int((mp_int_t)m.pool_chunks);
    return mp_obj_new_tuple(7, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_alloc_stats_obj, mod_alloc_stats);

// sram_report() -> (sram_free_min, psram_fallback, floor), or None on a tier
// whose allocator has one region to choose from (#211).
//
// What the RUN just had, not what the session accumulated: run_begin resets
// both meters, close() does not, so the exit boundary reads the run that ended.
// `psram_fallback` is the field that matters -- a BOOLEAN about a regime
// change, because a cart that outgrows the floor does not fail, it silently
// starts allocating from PSRAM and gets about twice as slow (#67).
//
// None, never a zeroed tuple, where the concept does not apply: a Python cart
// has no Lua allocator and the host has no second region, and both must stay
// distinguishable from a run that fitted with nothing to spare.
static mp_obj_t mod_sram_report(void)
{
    if (!moycore_lua_two_regions()) return mp_const_none;
    moycore_lua_meters_t m;
    moycore_lua_meters(&m);
    mp_obj_t t[3];
    t[0] = (m.sram_free_min == SIZE_MAX) ? mp_const_none
                                         : mp_obj_new_int((mp_int_t)m.sram_free_min);
    t[1] = mp_obj_new_bool(m.psram_fallback);
    t[2] = mp_obj_new_int((mp_int_t)m.sram_floor);
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_sram_report_obj, mod_sram_report);

#ifndef MOY_ON_BOARD
// sram_sim(bytes) -- arm the host's simulated internal-SRAM region, 0 to
// disarm; returns what is armed. The board reads that figure from the heap and
// this file is the only place the floor arithmetic lives, so this is how the
// fallback flag and the low-water mark are driven where tests run. Absent from
// every firmware build.
static mp_obj_t mod_sram_sim(mp_obj_t bytes_obj)
{
    return mp_obj_new_int((mp_int_t)moycore_lua_sram_sim((size_t)mp_obj_get_int(bytes_obj)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_sram_sim_obj, mod_sram_sim);
#endif

// pool_check() -> 0 when the pool's own invariants hold, else a negative code
// (README.md lists them). A TEST verb: the invariant that a block masks back
// to the chunk it came from cannot be seen from Python and does not fault when
// it breaks -- it writes through another chunk's header instead.
static mp_obj_t mod_pool_check(void)
{
    return MP_OBJ_NEW_SMALL_INT(moycore_lua_pool_check());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_pool_check_obj, mod_pool_check);


static const mp_rom_map_elem_t moycore_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__),    MP_OBJ_NEW_QSTR(MP_QSTR_moycore) },
    { MP_ROM_QSTR(MP_QSTR_run_begin),   MP_ROM_PTR(&mod_run_begin_obj) },
    { MP_ROM_QSTR(MP_QSTR_flag_xor),    MP_ROM_PTR(&mod_flag_xor_obj) },
    { MP_ROM_QSTR(MP_QSTR_p8_memory), MP_ROM_PTR(&mod_p8_memory_obj) },
    { MP_ROM_QSTR(MP_QSTR_register),    MP_ROM_PTR(&mod_register_obj) },
    { MP_ROM_QSTR(MP_QSTR_exec),        MP_ROM_PTR(&mod_exec_obj) },
    { MP_ROM_QSTR(MP_QSTR_own),         MP_ROM_PTR(&mod_own_obj) },
    { MP_ROM_QSTR(MP_QSTR_call),        MP_ROM_PTR(&mod_call_obj) },
    { MP_ROM_QSTR(MP_QSTR_menu_rows),   MP_ROM_PTR(&mod_menu_rows_obj) },
    { MP_ROM_QSTR(MP_QSTR_menu),        MP_ROM_PTR(&mod_menu_obj) },
    { MP_ROM_QSTR(MP_QSTR_world2d),     MP_ROM_PTR(&mod_world2d_obj) },
    { MP_ROM_QSTR(MP_QSTR_world2d_digest), MP_ROM_PTR(&mod_world2d_digest_obj) },
    { MP_ROM_QSTR(MP_QSTR_load),        MP_ROM_PTR(&mod_load_obj) },
    { MP_ROM_QSTR(MP_QSTR_layout),      MP_ROM_PTR(&mod_layout_obj) },
    { MP_ROM_QSTR(MP_QSTR_tick),        MP_ROM_PTR(&mod_tick_obj) },
    { MP_ROM_QSTR(MP_QSTR_TICK_DRAW),   MP_ROM_INT(1) },
    // The compiled cart: 1 when the engine is in this build (wasm_open works).
    { MP_ROM_QSTR(MP_QSTR_WASM),        MP_ROM_INT(MOYCORE_WASM) },
    { MP_ROM_QSTR(MP_QSTR_wasm_open),   MP_ROM_PTR(&moycore_wasm_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_files_keep),  MP_ROM_PTR(&moycore_files_keep_obj) },
    { MP_ROM_QSTR(MP_QSTR_files_room),  MP_ROM_PTR(&moycore_files_room_obj) },
    { MP_ROM_QSTR(MP_QSTR_files_kept),  MP_ROM_PTR(&moycore_files_kept_obj) },
    { MP_ROM_QSTR(MP_QSTR_wasm_quit),   MP_ROM_PTR(&moycore_wasm_quit_obj) },
    { MP_ROM_QSTR(MP_QSTR_wasm_interp), MP_ROM_PTR(&moycore_wasm_interp_obj) },
    { MP_ROM_QSTR(MP_QSTR_wasm_table),  MP_ROM_PTR(&moycore_wasm_table_obj) },
    { MP_ROM_QSTR(MP_QSTR_wasm_missing), MP_ROM_PTR(&moycore_wasm_missing_obj) },
    { MP_ROM_QSTR(MP_QSTR_take_frames), MP_ROM_PTR(&moycore_take_frames_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame),       MP_ROM_PTR(&moycore_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame_settle), MP_ROM_PTR(&moycore_frame_settle_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame_kept),  MP_ROM_PTR(&moycore_frame_kept_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame_presented), MP_ROM_PTR(&moycore_frame_presented_obj) },
    { MP_ROM_QSTR(MP_QSTR_tick_split),  MP_ROM_PTR(&mod_tick_split_obj) },
    { MP_ROM_QSTR(MP_QSTR_profile),     MP_ROM_PTR(&moycore_profile_obj) },
    { MP_ROM_QSTR(MP_QSTR_verb_stats),  MP_ROM_PTR(&moycore_verb_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_verb_reset),  MP_ROM_PTR(&moycore_verb_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_lua_profile), MP_ROM_PTR(&moycore_lua_profile_obj) },
    { MP_ROM_QSTR(MP_QSTR_lua_stats),   MP_ROM_PTR(&moycore_lua_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_lua_reset),   MP_ROM_PTR(&moycore_lua_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_lua_gc_mode), MP_ROM_PTR(&moycore_lua_gc_mode_obj) },
    { MP_ROM_QSTR(MP_QSTR_perf_counters), MP_ROM_PTR(&moycore_perf_counters_obj) },
    { MP_ROM_QSTR(MP_QSTR_perf_stats),  MP_ROM_PTR(&moycore_perf_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_perf_reset),  MP_ROM_PTR(&moycore_perf_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_perf_read),   MP_ROM_PTR(&moycore_perf_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_pmem_image),  MP_ROM_PTR(&mod_pmem_image_obj) },
    { MP_ROM_QSTR(MP_QSTR_pmem_to),     MP_ROM_PTR(&mod_pmem_to_obj) },
    { MP_ROM_QSTR(MP_QSTR_pmem_flush),  MP_ROM_PTR(&mod_pmem_flush_obj) },
    { MP_ROM_QSTR(MP_QSTR_lua_files),   MP_ROM_PTR(&mod_lua_files_obj) },
    { MP_ROM_QSTR(MP_QSTR_CartFiles),   MP_ROM_PTR(&cartfiles_type) },
    { MP_ROM_QSTR(MP_QSTR_retarget),    MP_ROM_PTR(&mod_retarget_obj) },
    { MP_ROM_QSTR(MP_QSTR_layer_bind),  MP_ROM_PTR(&mod_layer_bind_obj) },
    { MP_ROM_QSTR(MP_QSTR_image_put),   MP_ROM_PTR(&mod_image_put_obj) },
    { MP_ROM_QSTR(MP_QSTR_scene_put),   MP_ROM_PTR(&mod_scene_put_obj) },
    { MP_ROM_QSTR(MP_QSTR_layer_restore), MP_ROM_PTR(&mod_layer_restore_obj) },
    { MP_ROM_QSTR(MP_QSTR_close),       MP_ROM_PTR(&mod_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_gc),          MP_ROM_PTR(&mod_gc_obj) },
    { MP_ROM_QSTR(MP_QSTR_active),      MP_ROM_PTR(&mod_active_obj) },
    { MP_ROM_QSTR(MP_QSTR_use),         MP_ROM_PTR(&mod_use_obj) },
    { MP_ROM_QSTR(MP_QSTR_runs),        MP_ROM_PTR(&mod_runs_obj) },
    { MP_ROM_QSTR(MP_QSTR_heap),        MP_ROM_PTR(&mod_heap_obj) },
    { MP_ROM_QSTR(MP_QSTR_sheet_adopt), MP_ROM_PTR(&mod_sheet_adopt_obj) },
    { MP_ROM_QSTR(MP_QSTR_sheet_file),  MP_ROM_PTR(&mod_sheet_file_obj) },
    { MP_ROM_QSTR(MP_QSTR_sheet_read),  MP_ROM_PTR(&mod_sheet_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_flags_read),  MP_ROM_PTR(&mod_flags_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_SHEET_OWN),   MP_ROM_INT(1) },
    { MP_ROM_QSTR(MP_QSTR_WORLD_OWN),   MP_ROM_INT(1) },
    { MP_ROM_QSTR(MP_QSTR_svc_start),   MP_ROM_PTR(&modmoycore_svc_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_stop),    MP_ROM_PTR(&modmoycore_svc_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_info),    MP_ROM_PTR(&modmoycore_svc_info_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_reap),    MP_ROM_PTR(&modmoycore_svc_reap_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_tasks),   MP_ROM_PTR(&modmoycore_svc_tasks_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_step),    MP_ROM_PTR(&modmoycore_svc_step_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_reset),   MP_ROM_PTR(&modmoycore_svc_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_budget),  MP_ROM_PTR(&modmoycore_svc_budget_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_room),    MP_ROM_PTR(&modmoycore_svc_room_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_sram_floor), MP_ROM_PTR(&mod_set_sram_floor_obj) },
    // the key always, for the qstr scan, which reads no board's defines
#ifdef MOYCORE_DESK_FLOOR_KIB
    { MP_ROM_QSTR(MP_QSTR_DESK_SRAM_FLOOR), MP_ROM_INT(MOYCORE_DESK_FLOOR_KIB) },
#else
    { MP_ROM_QSTR(MP_QSTR_DESK_SRAM_FLOOR), MP_ROM_NONE },
#endif
    { MP_ROM_QSTR(MP_QSTR_sram_cap_next), MP_ROM_PTR(&mod_sram_cap_next_obj) },
    { MP_ROM_QSTR(MP_QSTR_alloc_stats), MP_ROM_PTR(&mod_alloc_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_sram_report), MP_ROM_PTR(&mod_sram_report_obj) },
#ifndef MOY_ON_BOARD
    { MP_ROM_QSTR(MP_QSTR_sram_sim),    MP_ROM_PTR(&mod_sram_sim_obj) },
#endif
    { MP_ROM_QSTR(MP_QSTR_pool_check), MP_ROM_PTR(&mod_pool_check_obj) },
    { MP_ROM_QSTR(MP_QSTR_get_global),  MP_ROM_PTR(&mod_get_global_obj) },
    { MP_ROM_QSTR(MP_QSTR_get_global_len), MP_ROM_PTR(&mod_get_global_len_obj) },
    { MP_ROM_QSTR(MP_QSTR_view),        MP_ROM_PTR(&mod_view_obj) },
    // The snapshot layout, exported so the Python side cannot drift from it.
    { MP_ROM_QSTR(MP_QSTR_SNAP_LEN),    MP_ROM_INT(SNAP_LEN) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_BTN),    MP_ROM_INT(SNAP_BTN) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_BTNP),   MP_ROM_INT(SNAP_BTNP) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_BTN_P1), MP_ROM_INT(SNAP_BTN_P1) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_BTNP_P1), MP_ROM_INT(SNAP_BTNP_P1) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_PLAYERS), MP_ROM_INT(SNAP_PLAYERS) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_TIME_MS), MP_ROM_INT(SNAP_TIME_MS) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_TOUCH_X), MP_ROM_INT(SNAP_TOUCH_X) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_TOUCH_Y), MP_ROM_INT(SNAP_TOUCH_Y) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_TOUCH_DOWN), MP_ROM_INT(SNAP_TOUCH_DOWN) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_TOUCH_MS), MP_ROM_INT(SNAP_TOUCH_MS) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_KEY),    MP_ROM_INT(SNAP_KEY) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_KEYP),   MP_ROM_INT(SNAP_KEYP) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_TEXTMODE), MP_ROM_INT(SNAP_TEXTMODE) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_QUIT),   MP_ROM_INT(SNAP_QUIT) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_FACE), MP_ROM_INT(SNAP_FACE) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_ROOM_X), MP_ROM_INT(SNAP_ROOM_X) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_ROOM_Y), MP_ROM_INT(SNAP_ROOM_Y) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_ROOM_W), MP_ROM_INT(SNAP_ROOM_W) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_ROOM_H), MP_ROM_INT(SNAP_ROOM_H) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_SLOT),   MP_ROM_INT(SNAP_SLOT) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_KEY_EVENT), MP_ROM_INT(SNAP_KEY_EVENT) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_KEY_PRESS), MP_ROM_INT(SNAP_KEY_PRESS) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_MODS),   MP_ROM_INT(SNAP_MODS) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_MATCH),  MP_ROM_INT(SNAP_MATCH) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_BTN_P0), MP_ROM_INT(SNAP_BTN_P0) },
    { MP_ROM_QSTR(MP_QSTR_SNAP_BTNP_P0), MP_ROM_INT(SNAP_BTNP_P0) },
    // ...and the audio queue's.
    { MP_ROM_QSTR(MP_QSTR_AQ_SLOTS),    MP_ROM_INT(AQ_SLOTS) },
    { MP_ROM_QSTR(MP_QSTR_AQ_MAX),      MP_ROM_INT(AQ_MAX) },
    { MP_ROM_QSTR(MP_QSTR_AQ_SFX),      MP_ROM_INT(AQ_SFX) },
    { MP_ROM_QSTR(MP_QSTR_AQ_MUSIC),    MP_ROM_INT(AQ_MUSIC) },
    { MP_ROM_QSTR(MP_QSTR_AQ_BEEP),     MP_ROM_INT(AQ_BEEP) },
    { MP_ROM_QSTR(MP_QSTR_AQ_MUSIC_STOP), MP_ROM_INT(AQ_MUSIC_STOP) },
    { MP_ROM_QSTR(MP_QSTR_AQ_SOUND_STOP), MP_ROM_INT(AQ_SOUND_STOP) },
    { MP_ROM_QSTR(MP_QSTR_AQ_VOLUME),   MP_ROM_INT(AQ_VOLUME) },
};
static MP_DEFINE_CONST_DICT(moycore_globals, moycore_globals_table);

const mp_obj_module_t moycore_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moycore_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moycore, moycore_user_cmodule);

// What each run row keeps against the gc (keep_get): its registered Python
// callables, which the Lua closures reference only by INDEX the collector
// cannot see, its layer restore state, its last view() answer and its p8
// machine's buffers. Cleared at the row's close.
MP_REGISTER_ROOT_POINTER(mp_obj_t moycore_keep);
// The PICO-8 machine's buffers p8_memory hands the next run_begin.
MP_REGISTER_ROOT_POINTER(mp_obj_t moycore_p8mem);
MP_REGISTER_ROOT_POINTER(mp_obj_t moycore_p8rom);
