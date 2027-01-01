// The settings store as a C ABI: system/settings as rows of JSON text.
//
// runtime/moy_spine.py's Settings is the interface and the reference; this is
// its native form. One row per
// top-level key, each holding its value's JSON text, kept as it was written and
// never re-serialised: a value read from the file goes back byte for byte.
// Keys are held decoded (UTF-8, possibly with NUL), written as JSON strings
// with only the escapes JSON requires.
//
// Loading is a scanner, not a tree: it walks the top-level object, splits key
// and value spans and refuses what is not JSON (RFC 8259, plus the NaN /
// Infinity / -Infinity tokens CPython's json reads and writes), a file nested
// deeper than MOY_SETTINGS_DEPTH containers (the file's object is the first,
// so a row's value holds at most MOY_SETTINGS_DEPTH - 1), and a
// key with a lone surrogate escape, which holds no UTF-8. A refused file
// changes nothing. The scanner reads untrusted bytes; fuzz_spine.c runs it
// under the sanitizers, and tests/test_moy_spine_twins.py holds it to CPython's
// json.
//
// A store counts the changes made since it was last clean: set and delete add
// one, a load or moy_settings_clean zeroes it. What persists a dirty store is
// its saver, which the binding registers (its save hook, behind a thunk), and
// moy_settings_flush calls it: a write made through C (native/moy_app's prefs)
// persists by the same path a write made through the binding does.
//
// THE ROWS ARE THE STORE and a write is one verb: no dict beside them, a read
// decodes a value afresh, and the binding's set encodes, marks dirty and
// flushes, so a write cannot be left out of the file by a caller that forgot
// to ask, and a key has one writer (the strike ledger's rows are CrashGuard's,
// through the same get and set). A saver that answers False (a card pulled)
// leaves the store dirty and the next write carries the change. On a board
// the rows are the kernel's (moy_spine.kernel_settings): a VM stop leaves
// them, and their saver goes with the VM that registered it.
//
// THE FORMAT is json.dumps's object, rows in file order, pinned as literal
// bytes by tests/test_moy_spine.py. It does not migrate: a file the scanner
// refuses reads as absent ({}), CLAUDE.md's strict readers.
//
// Every byte comes from the moy_htab_mem_t the store is made with.

#ifndef MOY_SETTINGS_H
#define MOY_SETTINGS_H

#include <stddef.h>
#include <stdint.h>

#include "moy_htab.h"

#define MOY_SETTINGS_DEPTH 32u

enum {
    MOY_SETTINGS_OK = 0,
    MOY_SETTINGS_BADJSON = 1,   // not a JSON object / value, or too deep
    MOY_SETTINGS_NOMEM = 3,     // the allocator refused; nothing changed
    MOY_SETTINGS_BADKEY = 5,    // an empty key
};

typedef struct moy_settings moy_settings_t;

moy_settings_t *moy_settings_new(const moy_htab_mem_t *mem);    // or NULL
void moy_settings_free(moy_settings_t *s);                      // NULL is a no-op

// OK when `text` is exactly one JSON value (whitespace around it allowed) that
// a row may hold, nested at most MOY_SETTINGS_DEPTH - 1 deep, else BADJSON.
int moy_settings_validate(const char *text, size_t len);

// Replace every row with the object `text` holds: OK and the row count in
// `rows`, BADJSON or NOMEM. A repeated key keeps its first position and its
// last value. The store is clean after it.
int moy_settings_load(moy_settings_t *s, const char *text, size_t len,
                      uint32_t *rows);

// 1 and the row's text when the key has one, else 0.
int moy_settings_get(const moy_settings_t *s, const char *key, size_t key_len,
                     const char **json, size_t *json_len);
// OK, BADKEY, BADJSON (`json` is not one value) or NOMEM. A new key goes last.
// The store is dirty after it.
int moy_settings_set(moy_settings_t *s, const char *key, size_t key_len,
                     const char *json, size_t json_len);
// 1 when the key had a row, else 0; the store is dirty after a 1.
int moy_settings_delete(moy_settings_t *s, const char *key, size_t key_len);

// AN APP'S SERVICE: what the rows keep of one, by its cart's id: its switch
// (`service_run`), its restart policy, the memory it asked for, and the crash
// guard's strikes and that they turned it off (crash_guard.Autorun, by the
// role and the id's first 23 bytes). An app's removal takes them, so the app
// installed again starts as a new one; an update keeps them.
//
// Row `key`'s object without its member `name`, or its array without that
// string: 1 when it had one, 0 when not, -1 with no memory for the new text.
// A row left empty goes, unless `keep`.
int moy_settings_without(moy_settings_t *s, const char *key, const char *name, int keep);
// Every row of service `name` so, and with `consent` the app's own record of
// it (app_perms.Consent, for a store whose console keeps no copy of them): 1
// when one changed, 0, or -1.
int moy_settings_forget_service(moy_settings_t *s, const char *name, int consent);

// THE SETTINGS LOCK. The kernel's rows are written by the VM's Python (its
// Settings binding) and by a program's own task (native/moy_app's prefs rows),
// so every reader and writer of a store that two tasks reach holds this lock,
// one for every store, recursive for its holder: around a read and its use
// of the text moy_settings_get or moy_settings_at handed it, around a size
// query and the call that fills it (moy_settings_dump, moy_settings_file),
// and around a write. set, delete, load, load_file and flush take it
// themselves; flush holds it across the saver, so a write made while the
// file is written waits and the file the saver writes is the rows' last. A
// FreeRTOS mutex on a board, a pthread one on the host and the desktop,
// nothing in the threadless browser.
void moy_settings_lock(void);
void moy_settings_unlock(void);

// What writes the file, from the rows it reads itself (moy_settings_file);
// nonzero when it landed.
typedef int (*moy_settings_save_fn)(void *ctx);
// Register `fn` (NULL: none) and its `ctx`; moy_settings_saver_ctx reads it back.
void moy_settings_saver(moy_settings_t *s, moy_settings_save_fn fn, void *ctx);
void *moy_settings_saver_ctx(const moy_settings_t *s);
// 1 when the store is clean afterwards: it was, or the saver landed the file;
// 0 when it stays dirty (no saver, the saver failed).
int moy_settings_flush(moy_settings_t *s);

// The changes since the store was last clean.
uint32_t moy_settings_dirty(const moy_settings_t *s);
// A write said to have landed did not: the store dirty again, its rows and
// their gen as they were. Takes the settings lock and no memory.
void moy_settings_unlanded(moy_settings_t *s);
// The changes since the store was made -- each set, delete and load one,
// clean or not, wrapping: a reader keyed on what the rows hold compares
// this, not the rows' text.
uint32_t moy_settings_gen(const moy_settings_t *s);
// The gen its key's row was last written at (a set, or the load that read it),
// or 0 for no row: a reader keyed on one row compares this, and another row's
// write leaves it. Takes the settings lock.
uint32_t moy_settings_stamp(const moy_settings_t *s, const char *key, size_t key_len);
void moy_settings_clean(moy_settings_t *s);

uint32_t moy_settings_count(const moy_settings_t *s);
// Row `i` in order: 1 and its key and text, or 0 past the end.
int moy_settings_at(const moy_settings_t *s, uint32_t i, const char **key,
                    size_t *key_len, const char **json, size_t *json_len);

// THE SETTINGS FILE, system/settings (docs/os_2026-11/system.md section 5),
// is the rows as plain text: one `key = <JSON text>` a line, sorted by key's
// bytes (code point order), each line ending in a newline. Reading it, a
// blank line and a `#` comment are skipped; a line that is not `key = value`
// with a key moy_settings_key_ok takes and a value moy_settings_validate
// takes is passed over and counted, the rest still read; the spaces and tabs
// around the key and the value are dropped. This is the one reader and the
// one writer of the file: runtime/carts/moy_docs.py's parse_settings and
// settings_text call them, and the C shell's `settings` reads and writes the
// file through them while no VM runs (native/moy_sh/moy_sh_board.c).

// A key the file can hold: not empty, not starting with `#`, and no space,
// tab, `=`, CR or LF in it.
int moy_settings_key_ok(const char *key, size_t len);
// Replace every row with the lines of the file `text` holds: OK, the rows in
// `rows` and the lines passed over in `passed` (NULL: not asked), or NOMEM
// with the store as it was. A repeated key keeps its first position and its
// last value. The store is clean after it.
int moy_settings_load_file(moy_settings_t *s, const char *text, size_t len,
                           uint32_t *rows, uint32_t *passed);
// The file's text for the rows, a row whose key the file cannot hold left
// out and a line break in a value's JSON written as a space (JSON holds one
// only between tokens): up to `cap` bytes (no NUL), and the length the whole
// needs.
size_t moy_settings_file(const moy_settings_t *s, char *out, size_t cap);

// The rows as one JSON object, the saver's text: "{" rows joined with ", "
// as `"key": text` "}". Writes up to `cap` bytes (no NUL) and returns the
// length the whole needs, as snprintf does; `out` may be NULL when `cap` is 0.
size_t moy_settings_dump(const moy_settings_t *s, char *out, size_t cap);

// THE APPS' PREFS (docs/os_2026-11/between_apps.md section 2): every app's
// prefs rows, one store a namespace, none of them in system/settings. The
// prefs role (native/moy_app) answers an app's `prefs.get(key)` from row
// `key` of its namespace's store, and each store is kept in its app's
// private folder as a file in THE SETTINGS FILE's format
// (runtime/carts/moy_docs.py's PREFS_NAME). A table holds the stores: a
// namespace's is made when it is first asked for with `make`, and lives as
// long as the table, so a store's address never goes stale under a reader;
// drop and clear empty stores, they free none. Each store's saver is the
// table's, handed the namespace. Every call takes THE SETTINGS LOCK.
#define MOY_PREFS_NS_MAX 63u    // a namespace's bytes (native/moy_app's MOY_APP_ID_MAX)

typedef struct moy_prefs moy_prefs_t;

moy_prefs_t *moy_prefs_new(const moy_htab_mem_t *mem);         // or NULL
void moy_prefs_free(moy_prefs_t *p);                            // NULL is a no-op

// Namespace `ns`'s store: made empty where `make` asks and none is held;
// NULL where none is held and `make` is 0, for a namespace empty or longer
// than MOY_PREFS_NS_MAX, or with no memory.
moy_settings_t *moy_prefs_rows(moy_prefs_t *p, const char *ns, size_t n, int make);
uint32_t moy_prefs_count(const moy_prefs_t *p);
// Store `i` in the order made: 1 and its namespace and rows, or 0 past the end.
int moy_prefs_at(const moy_prefs_t *p, uint32_t i, const char **ns, size_t *n,
                 moy_settings_t **rows);
// Every store emptied and clean (a start that loads the files next).
void moy_prefs_clear(moy_prefs_t *p);

// What writes a namespace's file: called with the namespace and its rows
// (moy_settings_file is their text); nonzero when it landed.
typedef int (*moy_prefs_save_fn)(void *ctx, const char *ns, size_t n, moy_settings_t *rows);
void moy_prefs_saver(moy_prefs_t *p, moy_prefs_save_fn fn, void *ctx);
void *moy_prefs_saver_ctx(const moy_prefs_t *p);
// Every dirty store flushed: 1 when all are clean afterwards.
int moy_prefs_flush(moy_prefs_t *p);
// The changes to any store since the table was made, wrapping: a reader
// keyed on what the stores hold compares this.
uint32_t moy_prefs_gen(const moy_prefs_t *p);

// THE MERGE. A namespace's file also crosses whole between a board and the
// page it serves (runtime/carts/moy_sync.py's APPS_ROOT), and each end may
// have changed other keys since the two last agreed, so a file that lands is
// merged key by key against a BASE, the text the two ends last agreed on:
// agree records it (the text the board served its page), merge takes a
// landed text and makes it the base after. Merging, a key the landed text
// holds at the base's text is this end's to keep; any other it holds is set;
// a key the base held and the landed text does not is deleted; a key neither
// the base nor the landed text holds is this end's, kept. With no base yet
// (agree never ran for the namespace) every key the text holds is set and
// none deleted. The store is dirty after a merge, as the file on disk then
// holds the other end's text. 1, or 0 for a text that will not parse or no
// memory (a merge then sets what it could, and the base is gone).
int moy_prefs_agree(moy_prefs_t *p, const char *ns, size_t n, const char *text, size_t len);
int moy_prefs_merge(moy_prefs_t *p, const char *ns, size_t n, const char *text, size_t len);

#endif // MOY_SETTINGS_H
