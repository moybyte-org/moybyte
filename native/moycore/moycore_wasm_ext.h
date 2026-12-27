// Moybyte's own extensions for a compiled cart (moy-spec SPEC.md 16.2 and
// 10): the import modules through which a "runtime": "wasm" cart reaches the
// superset verbs a Python and a Lua cart hold by name, each module named for
// the extension the cart's manifest declares to import from it. The rows are
// Moybyte's (docs/moy_cart_api.md, "A compiled cart's Moybyte verbs"), typed
// by libmoy's check as the "moy" table's are; sdk/include/moybyte/cart.h
// declares them for C.
//
//   moybyte.scenes
//     scene(name, name_n, out, cap) -> i32     scene `name`'s actors (name_n 0:
//                                              the active one), as many
//                                              MOYCORE_ACTOR-byte records as
//                                              fit at `out`; the actor count,
//                                              -1 for no such scene
//     load_scene(name, name_n) -> i32          make it the active scene: its
//                                              actor count, -1 for no such
//                                              scene (the active one unchanged)
//     scene_name(i, dst, cap) -> i32           the i-th scene's name (0 the
//                                              default): its length, -1 past
//                                              the last
//     scene_flags(name, name_n, i, dst, cap)   the i-th actor's "flags" object
//                                     -> i32   as JSON text: its length, 0 for
//                                              none, -1 for no such actor
//   moybyte.images
//     image(name, name_n) -> i32               the paint image's handle, 0 for
//                                              none (Python's None)
//     image_size(h) -> i32                     its width << 16 | its height, 0
//                                              for no such handle
//     image_spr(h, x, y)                       it placed at x, y on the draw
//                                              target (the screen, or the layer
//                                              `target` chose), under its
//                                              camera, clip, pal and palt; an
//                                              index past the palette is not
//                                              drawn
//     image_sspr(h, sx, sy, sw, sh, dx, dy,    its sw x sh region at sx, sy
//                dw, dh, colorkey, flip)       stretched to dw x dh at dx, dy
//                                              as sspr stretches the sheet,
//                                              colorkey transparent (-1 none)
//                                              and flip as spr's; a sample past
//                                              the image draws nothing
//     image_background(h)                      it on a clear screen under each
//                                              _draw from here on, in place of
//                                              background's colour, whichever is
//                                              called last; 0 for neither
//   moybyte.prefs
//     get(key, key_n, json, cap) -> i32        the value of `key` as JSON text:
//                                              its length, -8 (ABSENT) for a
//                                              key never set
//     set(key, key_n, json, json_n) -> i32     `key` set to the JSON value: 0,
//                                              -7 (BAD) for text that is no
//                                              JSON value
//     clear(key, key_n) -> i32                 `key` gone: 0, -8 for none
//   The game's prefs (docs/app_api_v1.md section 5): an app's "moybyte.app"
//   prefs rows, served from the grant the Player makes a game's run
//   (native/moy_app/moy_app_wasm.h's moy_app_wasm_prefs_*); a negative
//   answer is moy_app.h's code negated.
//   moybyte.world
//     The 2D event world: moycore_world_wasm.h, its rows and its tick. A build
//     without native/moy_world has none of its rows.
//
// A name and a buffer are a pointer and its length ('*~'), never
// NUL-terminated; an answer longer than its buffer is cut, its whole length
// still answered. The scenes and paint images are the run's own tables
// (moycore_lua.h), handed over before the load as a Lua run's are. A call from
// one of par's items traps, as a "moy" import does.
//
// Included by moycore_wasm.c (the boards and the browser) and by
// runtime/host/moyhost_wasm.c (the host): one body, as libmoy's table is.

#ifndef MOYCORE_WASM_EXT_H
#define MOYCORE_WASM_EXT_H

#include <stdint.h>
#include <string.h>

#include "moy.h"
#if __has_include("libmoy/moy_wasm.h")
#include "libmoy/moy_wasm.h"   // the boards' and the browser's staging
#else
#include "moy_wasm.h"          // the host's include path
#endif
#include "moycore_lua.h"
#include "moycore_run.h"
#include "moycore_wasm_cover.h"

// The extensions by bit, in the order Python lists them
// (runtime/run/lua_ext.py's WASM_EXTS).
#define MOYCORE_EXT_SCENES 1u
#define MOYCORE_EXT_IMAGES 2u
#define MOYCORE_EXT_PREFS  4u
#define MOYCORE_EXT_WORLD  8u
#define MOYCORE_EXT_COUNT  4u

static const char MX_ITEM[] = "moy: an import called from a par item";

// The binding behind a call, or NULL with the cart trapped: a call from one
// of par's items, or before the cart was bound.
static moy_wasm *mx_bound(void *e)
{
#ifdef MOY_WASM_JS
    moy_wasm *w = (moy_wasm *)e;
    if (w != NULL && w->items) {
        if (!w->trap) w->trap = MX_ITEM;
        return NULL;
    }
    return w;
#else
    wasm_module_inst_t inst = e ? wasm_runtime_get_module_inst((wasm_exec_env_t)e) : NULL;
    moy_wasm *w = inst ? (moy_wasm *)wasm_runtime_get_custom_data(inst) : NULL;
    if (inst == NULL) return NULL;
    if (w == NULL) {
        wasm_runtime_set_exception(inst, "moy: an import ran before the cart was bound");
        return NULL;
    }
    if (w->items) {
        wasm_runtime_set_exception(inst, MX_ITEM);
        return NULL;
    }
    return w;
#endif
}

// -- moybyte.scenes -----------------------------------------------------------

static int32_t mx_scene(void *e, const uint8_t *name, uint32_t n, uint8_t *out, uint32_t cap)
{
    if (!mx_bound(e)) return -1;
    return moycore_scene_rows(n ? (const char *)name : NULL, n, out, cap);
}

static int32_t mx_load_scene(void *e, const uint8_t *name, uint32_t n)
{
    if (!mx_bound(e)) return -1;
    return moycore_scene_load((const char *)name, n);
}

static int32_t mx_scene_name(void *e, int32_t i, uint8_t *dst, uint32_t cap)
{
    if (!mx_bound(e)) return -1;
    return moycore_scene_name(i, dst, cap);
}

static int32_t mx_scene_flags(void *e, const uint8_t *name, uint32_t n, int32_t i,
                              uint8_t *dst, uint32_t cap)
{
    if (!mx_bound(e)) return -1;
    return moycore_scene_flags(n ? (const char *)name : NULL, n, i, dst, cap);
}

// -- moybyte.images -----------------------------------------------------------

static int32_t mx_image(void *e, const uint8_t *name, uint32_t n)
{
    if (!mx_bound(e)) return 0;
    int32_t h = moycore_image_find((const char *)name, n);
    return h > 0 ? h : 0;
}

static int32_t mx_image_size(void *e, int32_t h)
{
    uint32_t w = 0, ht = 0;
    if (!mx_bound(e) || moycore_image_pix(h, &w, &ht) == NULL) return 0;
    return (int32_t)((w & 0xFFFFu) << 16 | (ht & 0xFFFFu));
}

// Before a draw on the target: a frame the screen lacks is written first (a
// JavaScript engine's frame never stays in the cart's memory).
static void mx_drawn(moy_wasm *w)
{
#ifndef MOY_WASM_JS
    if (w->target == w->screen && (w->owed || w->kept)) {
        if (!w->owed) {
            w->owed = w->kept;
            w->kept = NULL;
        }
        moy_wasm_settle(w);
    }
#else
    (void)w;
#endif
}

// libmoy's moy_bitmap_sspr, as a Python and a Lua cart's sspr(image, ...)
// draw: through the target's store, palt, camera and clip; image_spr is its
// whole picture at 1:1.
static void mx_image_draw(void *e, int32_t h, int32_t sx, int32_t sy, int32_t sw,
                          int32_t sh, int32_t dx, int32_t dy, int32_t dw, int32_t dh,
                          int32_t ck, int32_t flip, int whole)
{
    moy_wasm *w = mx_bound(e);
    uint32_t iw = 0, ih = 0;
    const uint8_t *pix = w ? moycore_image_pix(h, &iw, &ih) : NULL;
    moy_bitmap b;
    if (pix == NULL) return;
    mx_drawn(w);
    b.pix = pix;
    b.w = (int)iw;
    b.h = (int)ih;
    if (whole) {
        sw = dw = (int32_t)iw;
        sh = dh = (int32_t)ih;
    }
    moy_bitmap_sspr(w->target, &b, sx, sy, sw, sh, dx, dy, dw, dh, ck, flip);
}

static void mx_image_spr(void *e, int32_t h, int32_t x, int32_t y)
{
    mx_image_draw(e, h, 0, 0, 0, 0, x, y, 0, 0, -1, 0, 1);
}

static void mx_image_sspr(void *e, int32_t h, int32_t sx, int32_t sy, int32_t sw,
                          int32_t sh, int32_t dx, int32_t dy, int32_t dw, int32_t dh,
                          int32_t ck, int32_t flip)
{
    mx_image_draw(e, h, sx, sy, sw, sh, dx, dy, dw, dh, ck, flip, 0);
}

static void mx_image_background(void *e, int32_t h)
{
    moy_wasm *w = mx_bound(e);
    if (w == NULL) return;
    moycore_RUN.bg_image = h;
    w->con->has_bg = 0;
}

// The declared picture, before the cart's _draw: whatever camera, clip and
// pal the cart left.
static void mx_backdrop(moy_wasm *w)
{
    uint32_t iw, ih;
#if MOY_WASM
    if (w->con->has_bg) moycore_wasm_cover(w);      // libmoy paints it
#endif
    const uint8_t *pix = moycore_RUN.bg_image && !w->con->has_bg
        ? moycore_image_pix(moycore_RUN.bg_image, &iw, &ih) : NULL;
    if (pix == NULL) return;
#if MOY_WASM
    moycore_wasm_cover(w);
#endif
    mx_drawn(w);
    moy_canvas c = *w->screen;
    moy_bitmap b = { .pix = pix, .w = (int)iw, .h = (int)ih };
    moy_reset_state(&c);
    moy_cls(&c, 0);
    moy_bitmap_sspr(&c, &b, 0, 0, b.w, b.h, 0, 0, b.w, b.h, -1, 0);
}

// -- moybyte.prefs ------------------------------------------------------------

// native/moy_app's rows; weak, so an image without the app ABI answers
// ABSENT (-8) for each, as a run with no grant does.
#pragma weak moy_app_wasm_prefs_get
#pragma weak moy_app_wasm_prefs_set
#pragma weak moy_app_wasm_prefs_clear
int32_t moy_app_wasm_prefs_get(void *e, const uint8_t *key, uint32_t key_n, uint8_t *json,
                               uint32_t json_cap);
int32_t moy_app_wasm_prefs_set(void *e, const uint8_t *key, uint32_t key_n,
                               const uint8_t *json, uint32_t json_n);
int32_t moy_app_wasm_prefs_clear(void *e, const uint8_t *key, uint32_t key_n);
#define MX_ABSENT (-8)

static int32_t mx_prefs_get(void *e, const uint8_t *key, uint32_t n, uint8_t *json,
                            uint32_t cap)
{
    if (!mx_bound(e)) return MX_ABSENT;
    return moy_app_wasm_prefs_get ? moy_app_wasm_prefs_get(e, key, n, json, cap) : MX_ABSENT;
}

static int32_t mx_prefs_set(void *e, const uint8_t *key, uint32_t n, const uint8_t *json,
                            uint32_t jn)
{
    if (!mx_bound(e)) return MX_ABSENT;
    return moy_app_wasm_prefs_set ? moy_app_wasm_prefs_set(e, key, n, json, jn) : MX_ABSENT;
}

static int32_t mx_prefs_clear(void *e, const uint8_t *key, uint32_t n)
{
    if (!mx_bound(e)) return MX_ABSENT;
    return moy_app_wasm_prefs_clear ? moy_app_wasm_prefs_clear(e, key, n) : MX_ABSENT;
}

#if MOYCORE_WORLD
#include "moycore_world_wasm.h"
#endif

// -- the tables ---------------------------------------------------------------

// Each in strcmp order of its names, which WAMR's sorted registration takes
// as it stands (moy_wasm_register_rows).
static const NativeSymbol MX_SCENES[] = {
    { "load_scene", (void *)mx_load_scene, "(*~)i", NULL },
    { "scene", (void *)mx_scene, "(*~*~)i", NULL },
    { "scene_flags", (void *)mx_scene_flags, "(*~i*~)i", NULL },
    { "scene_name", (void *)mx_scene_name, "(i*~)i", NULL },
};

static const NativeSymbol MX_IMAGES[] = {
    { "image", (void *)mx_image, "(*~)i", NULL },
    { "image_background", (void *)mx_image_background, "(i)", NULL },
    { "image_size", (void *)mx_image_size, "(i)i", NULL },
    { "image_spr", (void *)mx_image_spr, "(iii)", NULL },
    { "image_sspr", (void *)mx_image_sspr, "(iiiiiiiiiii)", NULL },
};

static const NativeSymbol MX_PREFS[] = {
    { "clear", (void *)mx_prefs_clear, "(*~)i", NULL },
    { "get", (void *)mx_prefs_get, "(*~*~)i", NULL },
    { "set", (void *)mx_prefs_set, "(*~*~)i", NULL },
};

#define MX_ROWS(t) (uint32_t)(sizeof(t) / sizeof((t)[0]))

// The extensions, bit i the i-th (moycore_run.h's MOYCORE_EXT_NAMES).
static const char *const MX_NAMES[MOYCORE_EXT_COUNT] = { MOYCORE_EXT_NAMES };
static const moy_wasm_ext MOYCORE_EXTS[MOYCORE_EXT_COUNT] = {
    { MX_NAMES[0], MX_SCENES, MX_ROWS(MX_SCENES) },
    { MX_NAMES[1], MX_IMAGES, MX_ROWS(MX_IMAGES) },
    { MX_NAMES[2], MX_PREFS, MX_ROWS(MX_PREFS) },
#if MOYCORE_WORLD
    { MX_NAMES[3], MX_WORLD, MX_ROWS(MX_WORLD) },
#else
    { MX_NAMES[3], NULL, 0 },
#endif
};

// The extensions of `mask` (the ones the cart declares) into `out`, which
// holds MOYCORE_EXT_COUNT: how many.
static inline uint32_t moycore_wasm_exts(uint32_t mask, moy_wasm_ext *out)
{
    uint32_t n = 0;
    for (uint32_t i = 0; i < MOYCORE_EXT_COUNT; i++)
        if (mask & (1u << i)) out[n++] = MOYCORE_EXTS[i];
    return n;
}

#endif // MOYCORE_WASM_EXT_H
