// The catalogue (docs/history/kernel_store_2026-10.md section 6): the shelf's scan of
// a store root, one cart's entry read again, and the cart verbs that work on a
// whole folder.
//
// The scan's access pattern: one listing of the root, then per `.moy` folder
// one enter (moy_vol_enter), one listing, and an open of each file the
// listing shows; each manifest is read through moy_fs's recovering reader and
// normalised as runtime/carts/moy_carts.py's `entry` documents. An entry is handed
// to the caller's function whole and freed after it; the binding builds the
// dict the shelf takes. Fields the store does not interpret cross as the JSON
// text of their value. A folder that will not read is no entry, never an
// error: one bad folder never takes the shelf down.

#ifndef MOY_CAT_H
#define MOY_CAT_H

#include <stddef.h>
#include <stdint.h>

#include "moy_fs.h"

#define MOY_CAT_EXT ".moy"
#define MOY_CAT_FORMAT "moybyte-cart-v1"

// A JSON value's span in the entry's manifest text; `v` NULL when the
// manifest does not have it.
typedef struct {
    const char *v, *e;
} moy_cat_json_t;

// An int as Python's int() makes it of a JSON value (moy_json_int): kind 0 is
// int() raising (the default stands), 1 the value, 2 an int beyond 64 bits
// whose text is `json`.
typedef struct {
    int kind;
    int64_t value;
    moy_cat_json_t json;
} moy_cat_int_t;

// What a folder's listing says it holds: the row's bits.
enum {
    MOY_CAT_HAS_MAIN = 1u << 0,
    MOY_CAT_HAS_SPRITES = 1u << 1,
    MOY_CAT_HAS_MAP = 1u << 2,
    MOY_CAT_HAS_FLAGS = 1u << 3,
    MOY_CAT_HAS_CONFIG = 1u << 4,
    MOY_CAT_HAS_SCENES = 1u << 5,
    MOY_CAT_HAS_COVER = 1u << 6,
    MOY_CAT_HAS_JOURNAL = 1u << 7,
    MOY_CAT_GRADUATED = 1u << 8,
    MOY_CAT_BROKEN = 1u << 9,
    MOY_CAT_COMPILED = 1u << 10,
};

// The input kinds a manifest's "input" may name, in INPUT_KINDS's order.
#define MOY_CAT_INPUT_KINDS 3

// One cart's entry. Every pointer is good until the function it was handed to
// returns.
#define MOY_CAT_TAGS_MAX 8      // SPEC.md 3.7: the entries of `tags` a host reads
#define MOY_CAT_TAG_MAX 16      // ... and the characters in one
#define MOY_CAT_DESC_MAX 240    // ... and the bytes of a `description`

typedef struct {
    const char *folder;         // its name in the root, NUL-terminated
    size_t folder_n;
    const char *id;             // #162: the manifest's "id", else the folder's stem
    size_t id_n;
    const char *broken;         // NULL, or why the manifest would not read
    const char *man;            // the manifest's text (a synthesised one when broken)
    size_t man_n;
    int spec;                   // "format": "moy-" and a level (SPEC.md 13)
    int compiled;               // "runtime": "wasm", or a native cart
    const char *main;           // the main script's name, decoded
    size_t main_n;
    // The manifest's fields as they stand; the defaults are the binding's.
    moy_cat_json_t title, author, type, runtime, format, fps, palette,
        extensions, edit, permissions, required, handles, receives, achievements, writable,
        pictures, entries,
        screen,                 // moybyte.min_screen: the least screen it is for, [w, h]
        saver,                  // moybyte.saver: its pictures as a screensaver, {"WxH": name}
        native,                 // moybyte.native: a native cart's chips, when a list
        needs;                  // "needs", an object: what it cannot be played without (SPEC.md 7.3)
    int writable_ok;            // the cart's "writable" is a list of strings
    moy_cat_int_t version, memory;
    moy_cat_int_t audio_ring;   // moybyte.audio_ring: the render-ahead ring's depth
    moy_cat_int_t api;          // moybyte.api: the console API level the cart needs
    int graduated;
    int glass;                  // a per-glass wallpaper: moybyte.glass is JSON true
    int animates;               // an app drawn every frame: moybyte.animates is JSON true
    int front;                  // an app that can be the console's front page: moybyte.front is JSON true
    int wasi;                   // a WASI app the Player runs: moybyte.wasi is JSON true
    int read_only;              // a shipped cart the Editor opens read-only: moybyte.read_only is JSON true
    int buttons;                // "buttons": a bit for each optional button the cart
                                // reads, at its SPEC.md 7.3 index (run 6 to start 12)
    int icon_ok;                // the normalised icon: tile, w, h
    int64_t icon[3];
    size_t input_n;             // -1 cast: None; else the kinds, in order
    const uint8_t *input;
    int canvas;                 // 0 None, 1 (w, h) in the set, 2 the raw value
    uint16_t canvas_w, canvas_h;
    moy_cat_json_t canvas_raw;
    // SPEC.md 3.7, each read as a host reads it (runtime/carts/cart_listing.py) and
    // absent when it degrades: the description's text (NULL for none), the
    // genre (a MOY_CAT_GENRES name, NULL for none) and the tags that are tags.
    const char *desc;
    size_t desc_n;
    const char *genre;
    size_t tags_n;
    char tags[MOY_CAT_TAGS_MAX][MOY_CAT_TAG_MAX + 1];
    uint32_t has;               // MOY_CAT_HAS_* from the listing
    uint32_t cover_size;
    size_t scenes_n;            // scene_names, in order
    const char *const *scenes;
    const size_t *scene_n;
    int rows;                   // icon_rows: 0 None, else (pw, ph, want)
    uint16_t pw, ph;
    const char *const *want;    // ph rows; NULL is None
    const size_t *want_n;
} moy_cat_entry_t;

#define MOY_CAT_NO_INPUT ((size_t)-1)

// Called once per entry; a nonzero return stops the walk and is returned.
typedef int (*moy_cat_fn)(void *ctx, const moy_cat_entry_t *e);

// What a folder that is no entry says, for the binding to print: `what` is
// "manifest bad", "main missing" or "unreadable", `detail` NULL or why.
typedef void (*moy_cat_note_fn)(void *ctx, const char *what, const char *path,
                                const char *detail);

// Every cart folder under `root` (an absolute path), in folder-name order:
// 0, MOY_FS_NONE when the root will not list, or the callback's return.
int moy_cat_scan(const char *root, moy_cat_fn fn, moy_cat_note_fn note,
                 void *ctx);
// The entry of the folder at `path`: 0 after `fn`, MOY_FS_NONE when it is no
// cart, or the callback's return.
int moy_cat_entry(const char *path, moy_cat_fn fn, moy_cat_note_fn note,
                  void *ctx);

// A Lua cart's scripts in the order a state of it loads them (SPEC.md 4,
// native/moy_store/code_area.md section 5): MOY_CAT_LUA_WINDOW its window
// run's -- its "sources", or its main alone -- and MOY_CAT_LUA_SERVICE its
// service's -- its sources before its main, then the Lua entry its
// `moybyte.entries` names "service" (nothing where it names no Lua one).
// Only a `.lua` file inside the folder is a script. Each name goes to `fn`,
// NUL-terminated, with whether it is the cart's main; a nonzero return stops
// the walk. The names given, or -1 for a walk `fn` stopped.
#define MOY_CAT_SCRIPT_MAX 64
enum { MOY_CAT_LUA_WINDOW = 0, MOY_CAT_LUA_SERVICE = 1 };
typedef int (*moy_cat_script_fn)(void *ctx, const char *name, size_t n, int main);
int moy_cat_lua_order(const moy_cat_entry_t *e, int which, moy_cat_script_fn fn, void *ctx);

// A folder and everything in it removed; errors are ignored, as _rmtree does.
void moy_cat_rmtree(const char *path);
// A cart folder's files, every folder deep, copied into a fresh copy, leaving
// out what the copy writes itself or must not inherit: its manifest, config,
// `main`, saves, and the store's own list (moy_store_skip: its journal,
// thumbs, crash-safety leftovers). 0 with every other file there whole, else
// the first error, and what `dst` then holds is no copy: its caller removes
// it. A file the listing named that is not there to open is an error like any
// other, as a damaged card answers so for one that is.
int moy_cat_copy(const char *src, const char *dst, const char *main);

// The folder a cart named `title` (a title, or a slug already) is stored in:
// `<ns>.<slug>.moy`, or `<slug>.moy` with no `ns` (moy_store_base.cart_folder
// is its call, the `folder` row). Writes up to `cap` bytes and a NUL, returns
// the length the whole needs.
size_t moy_cat_folder(const char *title, size_t n, const char *ns, char *out,
                      size_t cap);
// Python's `_plain` and the listing's case rule, for the binding's tests.
int moy_cat_plain(const char *name, size_t n);

#endif // MOY_CAT_H
