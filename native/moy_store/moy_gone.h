// The carts deleted last, for a page that writes into this store from a copy of
// its own.

#ifndef MOY_GONE_H
#define MOY_GONE_H

#include <stddef.h>
#include <stdint.h>

#include "moy_fs.h"

// THE DELETED (`deleted.json` beside the carts folder): the cart folders
// deleted last, numbered, for a page that writes into this store from a copy of
// its own. The page's pull brings the list, each write of the page says how far
// it has read (`<id>.<n>`), and a write into a folder deleted since is refused
// (moy_sync_apply.c): a page that slept, or whose console restarted, never puts
// an old game's files into a new one of its name.
//   {"id": "<16 hex>", "n": 57, "from": 12, "carts": {"local.table.moy": 57, ..}}
// `id` is this list's own, so another store's never answers for it; `from` the
// number of the last one it no longer holds, past which a page knows nothing.
// The first pull makes it: a store no page read has none, and counts nothing.
// One that does not read is no list, and the next pull makes another.
//
// What a person typed into the old game stays on their page only while that
// game is open in its Editor there. A tab that fell asleep in the second after
// the Editor was left says that the change was not saved, but the text is gone.
#define MOY_GONE_FILE "deleted.json"
#define MOY_GONE_KEPT 64

typedef struct {
    moy_buf_t b;                    // the text, the caller's to free
    const char *id;                 // 16 characters of it
    uint32_t n, from;
    const char *carts, *carts_end;
} moy_gone_t;

// The list beside `root`: 0, or an errno value or MOY_FS_NONE with nothing to free.
int moy_gone_read(const char *root, moy_gone_t *g);
// An empty list, `id` its random bytes: 0, or an errno value.
int moy_gone_new(const char *root, const uint8_t id[8]);
// The cart folder at `cart` is about to be deleted: written before it goes, so
// a cut leaves one counted that is still there, never the other way round. A
// list that cannot be written is removed.
void moy_gone_note(const char *cart);
// Moves with every note of this console: a list read before it moved is old.
uint32_t moy_gone_seq(void);
// The number `at` (n bytes) says of this list, or -1 where it is none of it.
int64_t moy_gone_at(const moy_gone_t *g, const char *at, size_t n);
// Whether the cart folder `folder` was deleted after number `at`.
int moy_gone_since(const moy_gone_t *g, int64_t at, const char *folder);

#endif // MOY_GONE_H
