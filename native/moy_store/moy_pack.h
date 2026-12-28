// A cart as it travels (docs/history/kernel_store_2026-10.md section 8; #127, #122):
// the `.moy` archive and adopt, which moves a staged cart into its place on
// the shelf. The wire's skip rule it packs by is moy_fs.h's.
//
// The archive is the one every tier writes, the browser's export included (its
// VM runs this): STORED entries named `<folder>/<path>`, a fixed
// 1980-01-01 date, the central directory and its end record; files in name
// order, at most six folders deep. A reader takes stored and deflated entries
// (the image's uzlib), sizes from the central directory, strips the one top
// folder every entry sits under, and refuses a path that climbs, is absolute,
// or names what the wire skips. Both ways a file passes through a chunk
// buffer (and the deflate window), so a member of any size -- a compiled
// cart's module, its game data -- costs neither its size nor a cap.
// runtime/carts/moy_pack.py's pack/unpack/adopt are faces of these on every
// tier; tests/test_store_native.py pins them and a zip reader.

#ifndef MOY_PACK_H
#define MOY_PACK_H

#include <stddef.h>
#include <stdint.h>

#include "moy_fs.h"

// The cart folder at `cart` written to `dest` as an archive whose entries sit
// under `folder`: the number of files, or a negative errno value, that of a
// file or a folder there that would not read among them.
int moy_pack(const char *cart, const char *folder, const char *dest, int history);

// The members `rels` (each a folder or a file, a path relative to `base`; ""
// is `base` itself) written to `dest` as one archive whose entries sit under
// `folder`, each member's own path kept: the number of files, or a negative
// errno value. An absent member is left out. A file or a folder that is there
// and would not read (a damaged card) ends the archive with its error, or with
// `unread` given is named to it, by its path in the archive, and left out. The
// store's backup archive (runtime/carts/moy_backup.py) is this over the store's
// layout.
typedef void (*moy_pack_unread_fn)(void *ctx, const char *rel);
int moy_pack_paths(const char *base, const char *const *rels, size_t n, const char *folder,
                   const char *dest, int history, moy_pack_unread_fn unread, void *ctx);

// The archive at `archive` unpacked into the folder `dest` (made): the number
// of files, or a negative errno value (EINVAL: no archive). `top` gets the
// folder its entries sat under ("" for none), cut at `cap`.
int moy_unpack(const char *archive, const char *dest, char *top, size_t cap);
// moy_unpack, the journal let through with `history` (the format door's export
// is packed with it).
int moy_unpack_all(const char *archive, const char *dest, char *top, size_t cap,
                   int history);

// The staged cart folder `stage` moved to `target` by one rename; a cart
// already there goes aside to `<stage>.old` first and is removed after, so a
// cut leaves the old cart in place or aside, never half of either.
int moy_adopt(const char *stage, const char *target);

#endif // MOY_PACK_H
