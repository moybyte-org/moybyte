// moy_files: a compiled cart's written files (moy-spec SPEC.md 16.12), the
// store half, in C (docs/history/kernel_cartpath_2026-10.md §1, `cart_files.py`'s
// row), on every tier: tests/test_moy_files.py is its net, and
// runtime/carts/cart_files.py's `key`, which names an app's files on a VM, is
// held to it.
//
// WHERE: beside the carts store, the app's private folder `apps/<id>/`, <id>
// the cart folder's name less ".moy", so an install, an update or a push
// replaces the cart's folder and never touches them.
//
// ONE FLAT FOLDER PER CART: a path is one file named by its KEY: a-z, 0-9,
// '_', '-' and an inner '.' as they are, every other byte '%' and two
// lowercase hex digits, and a name Windows keeps for a device escaped at its
// first byte. A key never holds '~', and decodes back to its path for `list`.
//
// A WRITE IS WHOLE OR NOT AT ALL: "<key>~part", then "<key>~done" once the file
// is closed, then over "<key>". Opening a cart's files finishes what a power
// loss left: a "~done" replaces its file, a "~part" goes.
//
// ONE HELD FILE: a read opens the file it reads and keeps it open (moy_vol's
// MOY_VOL_HELD), so a cart streaming its data file in chunks opens it once;
// a write, an erase and the close let it go.
//
// ONE WRITER: the cart's session is the only thing that writes the folder, so
// what is written is read once at the open and kept; `where` and `name` touch
// the volume only for the cart's own folder's listing, once.
//
// Every path crosses as bytes (`n` long, no NUL needed). Pure C over moy_vol:
// nothing here knows which thread it runs on or what gate a board's volume
// needs; the caller holds both.

#ifndef MOY_FILES_H
#define MOY_FILES_H

#include <stddef.h>
#include <stdint.h>

#define MOY_FILES_NO_ROOM (-2)      // SPEC.md 16.12's write answers
#define MOY_FILES_FAILED (-3)
#define MOY_FILES_DEPTH 16          // how deep the listing walks the cart's folder
#define MOY_FILES_PATH 255          // the longest path a cart names, in bytes

// The key `path` is kept under, NUL-terminated in `out`: its length, or 0 when
// `cap` cannot hold it (a key is at most 3n + 1 bytes).
size_t moy_files_key(const uint8_t *path, size_t n, char *out, size_t cap);
// A key back to its path: the path's length, or -1 for a name that is no key
// (a "~" in it, a bad escape) or a path longer than `cap`.
int moy_files_path_of(const char *name, size_t n, uint8_t *out, size_t cap);
// The folder the cart at `cart_path` keeps its written files in: 0, or -1
// when `cap` is too small.
int moy_files_folder(const char *cart_path, char *out, size_t cap);

typedef struct moy_files moy_files_t;

// A FOLDER GRANT. A shared folder a cart's permission grants it (`files:roms`,
// native/moy_app/moy_app.h) reads in its files as its own under `prefix`
// ("Roms/"), and the file a run was opened with (runtime/system/
// cart_modules.py) as one name ("open.gbc", a prefix with no `/`):
// `moy_files_mount` registers one for the cart at `cart_path` before its run
// opens its files, and every session opened on that cart after reads and
// lists the folder's files by `prefix` + their path there, or the file by
// its name; two a session. Read only: a write or an erase under it is a
// written file's as any other path's. `dir` NULL takes the cart's away.
// MOY_FILES_MOUNTS at once, the oldest going: 0, or -1 for a prefix or a
// path too long.
// The console hands a run its grant among its "writable" entries, as one
// `<prefix>>/<folder path>` entry (runtime/system/folder_grants.py), which
// `moy_files_mounts_take` registers for the cart at `cart_path` and takes out
// of the NUL-joined `list` of `n` bytes, in place: the length left.
#define MOY_FILES_MOUNTS 8
#define MOY_FILES_MOUNT_SEP '>'
int moy_files_mount(const char *cart_path, const char *prefix, const char *dir);
size_t moy_files_mounts_take(const char *cart_path, char *list, size_t n);

// The written files of the cart at `cart_path`, for one session: what a power
// loss left put right, and what is written read. NULL with no memory.
moy_files_t *moy_files_open(const char *cart_path);
void moy_files_close(moy_files_t *f);

// The file holding the written copy of `path`, NUL-terminated in `out`: 1, or
// 0 with no written copy (or no room in `out`).
int moy_files_where(moy_files_t *f, const uint8_t *path, size_t n, char *out, size_t cap);
// Replace the written copy of `path` with `data`, whole: 0, MOY_FILES_NO_ROOM
// or MOY_FILES_FAILED.
int32_t moy_files_write(moy_files_t *f, const uint8_t *path, size_t n,
                        const uint8_t *data, uint32_t len);
// A WRITE IN THREE STEPS, for a caller that keeps a write's work on the
// medium off the task the cart's other file calls run on (a native game's,
// native/moy_elf/moy_os.c): moy_files_write_begin, on the session's task,
// readies the folder and names the staging file, "<key>~part", in `part`,
// and from it to the end the session holds no file open (a read opens and
// closes its own); moy_files_write_bytes, on any task that holds the store's
// lock for the file's volume (moy_vol_gate_enter), touches no session: it
// writes `data` to the staging file a piece at a time, the lock let go
// between two where a task waits for it (moy_store_yield), and makes it the
// written copy as moy_files_write does, the lock let go again before each
// of the two renames, and until it ends the write's files are its own: a
// second write of the path is refused and an open neither takes its "~part"
// away nor finishes its "~done"; moy_files_write_end, on the session's task and handed the bytes'
// answer, puts a new path in the session's list, or answers the refusal.
// moy_files_write is the three in a row. A write whose process ended before
// its end is on the medium as far as it got: a "~part" the next open takes
// away, or the written copy. Each begin that answered 0 has its end, several
// writes on their way at once each their own.
// moy_files_settle, under the store's lock, waits for the writes on their way
// in the folder `dir` (moy_files_folder; NULL: in any, which moy_save_wait of
// NULL does ahead of a restart), letting the lock go meanwhile: an
// open waits so, for a run opened again while its last write is on its way
// would read the save before it, and so does a removal of the folder, for
// FAT frees a file's blocks under the write that has it open.
int32_t moy_files_write_begin(moy_files_t *f, const uint8_t *path, size_t n, char *part,
                              size_t cap);
int32_t moy_files_write_bytes(const char *part, const uint8_t *data, uint32_t len);
int32_t moy_files_write_end(moy_files_t *f, const uint8_t *path, size_t n, int32_t wrote);
void moy_files_settle(const char *dir);
// read (SPEC.md 16.12) on `name` in the cart's own folder: its bytes from
// `offset`, at most `len` of them into `dst`, or with `len` 0 how many remain;
// 0 when it is absent or unreadable.
int32_t moy_files_read(moy_files_t *f, const char *name, uint32_t offset, uint8_t *dst,
                       uint32_t len);
// The same on the written copy of `path`: -1 when there is none.
int32_t moy_files_read_written(moy_files_t *f, const uint8_t *path, size_t n, uint32_t offset,
                               uint8_t *dst, uint32_t len);
// Whether `path`'s written copy is on the medium, by asking it for the file
// itself: 1, 0 where the medium says there is none, -1 where it will not say.
int moy_files_there(moy_files_t *f, const uint8_t *path, size_t n);
// Remove the written copy: 0, or -1 when there is none.
int32_t moy_files_erase(moy_files_t *f, const uint8_t *path, size_t n);
// The `index`-th path, in bytewise order, of the cart's files that begin with
// `prefix` -- its folder's and the written ones, each path once -- copied into
// `dst` (at most `cap` bytes): its full length, or -1 past the last.
int32_t moy_files_name(moy_files_t *f, const uint8_t *prefix, size_t pn, uint32_t index,
                       uint8_t *dst, uint32_t cap);

#endif // MOY_FILES_H
