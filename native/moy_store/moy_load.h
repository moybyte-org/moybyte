// Loading a cart (docs/history/kernel_store_2026-10.md section 7): its entry and
// every payload's bytes, read from inside its folder into one PSRAM arena.
//
// What runtime/carts/moy_carts.py's `load` documents: the
// main script through moy_fs's recovering reader, the other scripts in the
// manifest's `sources` order (a compiled cart's `src/` texts instead), the
// config (the manifest's under config.json's), the tile flags, the sheet,
// sounds, map, blocks, images and scenes, each optional one absent as NULL.
// A text that is not UTF-8 makes the cart unreadable, as a str would. The
// arena lives until the function handed the cart returns; in sprint 4 the
// cart path keeps it.

#ifndef MOY_LOAD_H
#define MOY_LOAD_H

#include "moy_cat.h"

typedef struct {
    const char *name;           // NUL-terminated
    size_t name_n;
    const char *text;           // NUL-terminated; NULL: a Lua script whose signed
                                // chunk lies beside it (moy_cart_t's `mpy`), or
                                // any Lua script of a lean load, not read
    size_t n;
} moy_load_file_t;

typedef struct {
    const char *p, *e;          // a JSON value's span; p NULL for none
} moy_load_json_t;

// An image of the folder's images.moypak (runtime/carts/moyimg.py, the
// pack's layout): its name and its .moyimg text's span in the pack.
typedef struct {
    const char *name;           // NUL-terminated
    size_t name_n;
    uint32_t at, n;
} moy_load_ref_t;

typedef struct {
    moy_cat_entry_t e;          // scenes/scene_n: the loaded scenes' order
    const char *src;            // the main script ("" for a compiled cart; NULL: mpy,
                                // or a lean load's Lua main)
    size_t src_n;
    const moy_load_file_t *before, *after;
    size_t before_n, after_n;
    moy_load_json_t cfg_manifest;   // the manifest's "config" (dict() of it)
    moy_load_json_t cfg_file;       // config.json, when it reads as JSON
    const char *flags, *sprites, *map;  // NULL: no such file, or a lean load
    size_t flags_n, sprites_n, map_n;
    moy_load_json_t sounds, blocks;     // when the file reads as JSON (sounds: not a lean load's)
    const moy_load_file_t *images, *scenes;   // a lean load's scenes: names, text NULL
    size_t images_n, scenes_n;
    // The images of images.moypak that no loose one names (a loose image
    // wins), in the pack's order: none without a pack, the entries a torn
    // directory read before it tore, and none whose span leaves the file.
    const moy_load_ref_t *packed;
    size_t packed_n;
    // A Python main's compiled copy beside it that names main as it stands
    // (native/moy_store/code_area.md section 3): its name, and its trailer's
    // flags (MOY_MPY_LAYOUT); or a Lua main's signed chunk beside it
    // (`main.luac`, tools/lua_sign.py), flags 0. `src` is then NULL: main's
    // text is not read.
    const char *mpy;            // NULL: none, or not current
    size_t mpy_n;
    uint32_t mpy_flags;
} moy_cart_t;

// The compiled copy's trailer, its last MOY_MPY_TRAILER bytes: main's length
// and crc32 (moy_fs_crc32) and its flags, little-endian, then MOY_MPY_MAGIC.
#define MOY_MPY_TRAILER 16u
#define MOY_MPY_MAGIC "MOYS"
#define MOY_MPY_LAYOUT 1u          // main defines a top-level _layout
#define MOY_MPY_SAVED 2u           // a console compiled and saved it: the 4 bytes
                                   // before the trailer are its firmware's 32-bit tag
                                   // (moy_code.build, code_area.current)

typedef int (*moy_load_fn)(void *ctx, const moy_cart_t *c);

// The cart at `path` whole: 0 after `fn`, MOY_FS_NONE when it is no cart (or
// will not load), or the callback's return. `lean` leaves the sheet's,
// the map's, the tile flags' and the scenes' texts, the sounds and a Lua
// cart's scripts' texts unread (`sprites`, `map`, `flags`, `sounds` and each
// such `text` NULL, `src` NULL with `mpy` NULL), each file's presence still
// checked: a run in C reads them out of the folder (moycore_lua_exec_file,
// moycore_files.h, the audio session's moy_audio.bank_file), and the readers
// that want the text read it there (moy_carts.source_text, the Project's
// builders).
int moy_cat_load(const char *path, int lean, moy_load_fn fn, moy_cat_note_fn note,
                 void *ctx);

#endif // MOY_LOAD_H
