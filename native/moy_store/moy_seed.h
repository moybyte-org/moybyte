// The seed (docs/history/kernel_store_2026-10.md section 7): a built-in from the
// packed roster written into a store root.
//
// runtime/carts/moy_seed.py's `seed_builtins` documents the rules: the
// manifest regenerated from the cart's fields
// in its key order, every payload the cart carries, and a cart's saves and
// config (pmem.bin, config.json) kept across a re-seed (moy_seed_room). A roster blob is one
// cart's JSON as raw deflate (tools/gen_device_carts.py --packed), inflated
// with the uzlib the image links for `deflate` into one PSRAM buffer, which is
// freed before the call returns. What to write is the caller's: the scan's
// rows carry each present built-in's version (moy_catalogue.seed).

#ifndef MOY_SEED_H
#define MOY_SEED_H

#include <stddef.h>
#include <stdint.h>

#include "moy_fs.h"

#define MOY_SEED_WBITS 15
#define MOY_SEED_MAX (4u << 20)     // what one cart may inflate to

// The roster blob `blob` inflated: 0 and its JSON text, or an errno value
// (EINVAL for a stream that is not one cart).
int moy_seed_inflate(const uint8_t *blob, size_t n, moy_buf_t *out);

// The version of the cart in the folder `d` into `*ver`: its manifest's
// "version" as Python's int() reads it, 0 when it has none or one int() does
// not read (a pre-versioning cart is the oldest), and the int64 bound on its
// side for one past it (no seed carries a version past int64, so the order
// against every seed stays the exact one). 1 when the folder's manifest reads
// as one, which a seeded folder is once whole, else 0.
int moy_seed_version(const char *d, int64_t *ver);

// Whether a seed at `ver` is written into the cart folder `d` (1) or not (0),
// the folder made ready for it when it is: an absent one takes it, a whole
// one at `ver` or newer does not, an older one is pruned to what a re-seed
// keeps (the kid's pmem.bin and config.json, their backups, and the manifest,
// which the seed replaces last, so a cut re-seed still reads as the older
// version), and one whose manifest does not read (a seed a power cut stopped:
// nothing in it is the kid's) is removed. One the medium would not read (a
// damaged card, no memory) is left as it is. The one version rule every seed
// goes through: moy_seed_write's, and seed_folders' on every tier. One a
// person changed is left whole at its version, whatever `ver` is.
int moy_seed_room(const char *d, int64_t ver);

// Whether a person changed the cart in the folder `d`, by what the console
// writes as they do: an entry or a snapshot in its undo history of anything
// but its settings, a save under way there, a theme's unfinished text, blocks
// the Editor or Junior saved, and in its manifest `graduated`, Junior's "grown"
// or a title that is not its folder's. One that cannot be read for now counts
// as changed. What no Editor wrote (a file a computer put there) leaves no
// sign. Asked only of a cart a newer seed is about to replace.
int moy_seed_changed(const char *d);

// One cart written at `root`/`folder` from the JSON text of its dict: 1
// written, 0 left (the folder holds a cart at the cart's version or newer),
// or a negative errno value, a folder the write made removed again (a store
// out of room keeps the room it had).
int moy_seed_write(const char *root, const char *folder, const char *json,
                   size_t n);

#endif // MOY_SEED_H
