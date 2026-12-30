// A cart's files (moy-spec SPEC.md 9.1) over the cart's own folder and its
// written files, the store a compiled run's are kept in
// (native/moy_store/moy_files.h). A Lua run's are bound into its console
// (moy.h's moy_host file fields), where libmoy's `read`, `write`, `erase` and
// `list` (moy_lua.c) hold every path to the manifest's "writable" and the
// 1 MiB cap before it reaches here. A Python cart's are the same store opened
// on its own (moycore_files_open), whose verbs hold its paths to the same
// rules (libmoy's moy_cartpath.h): modmoycore.c's CartFiles, and the host's
// runtime/host/moycore.py.
//
// Each op is one store op, run where the Lua run calls it -- the MicroPython
// task, or with no VM the VM service task (native/moy_play/moy_play.h) --
// inside the board's bus gate (moy_vol_gate_enter), and where the volume can
// raise (MicroPython's), under an nlr frame whose raise is the op's refusal.
// In the browser a write is refused when the page's keeper says it will not
// fit, and every write and erase is logged for the keeper as a compiled
// run's are (moycore_wasm.c's moycore_keep_*).

#ifndef MOYCORE_FILES_H
#define MOYCORE_FILES_H

#include <stddef.h>
#include <stdint.h>

#include "moy.h"
#include "moycore_run.h"

struct moycore_files;

// The files of the cart in folder `dir`, its "writable" entries `writable`
// (`n` bytes, NUL-joined; NULL or 0 for none), bound into `con` and held in
// `*slot`, replacing what the slot held. dir NULL unbinds. 0, or -1 when the
// store cannot be opened (the verbs then answer as a host with none).
int moycore_files_bind(moy_console *con, struct moycore_files **slot, const char *dir,
                       const char *writable, size_t n);
// The current Lua run's (moycore_lua.h's moycore_RUN): what the binding's
// `lua_files(dir, writable)` calls after the run opens. Its close unbinds.
int moycore_lua_files(const char *dir, const char *writable, size_t n);

// The files of the cart in folder `dir`, its "writable" entries as above, on
// their own: NULL when the store cannot be opened. Close lets them go.
struct moycore_files *moycore_files_open(const char *dir, const char *writable, size_t n);
void moycore_files_close(struct moycore_files *s);
// SPEC.md 9.1's verbs, each `name` NUL-terminated after its `n` bytes:
// read's bytes from `offset` into `dst` (with `dst` NULL how many there are),
// the written copy where the path is declared and one is kept, else the
// cart's own file, 0 for none; write's 0, -1, -2 or -3; erase's 0 or -1; and
// list's `index`th path beginning with `prefix`, its length (more than `cap`:
// only its length), or -1 past the last.
int32_t moycore_files_read(struct moycore_files *s, const char *name, size_t n,
                           uint32_t offset, uint8_t *dst, uint32_t len);
int32_t moycore_files_write(struct moycore_files *s, const char *path, size_t n,
                            const uint8_t *data, uint32_t len);
// write, its work on the medium off the console's task (moy_files.h, A WRITE
// IN THREE STEPS), for a native game's write (native/moy_elf/moy_os.c): on
// the console's task moycore_files_write_begin answers 0 and the staging
// file's path in `part`, or write's refusal; moycore_files_write_bytes, on
// the calling task, writes `data` and makes it the written copy under the
// store's lock and answers the write, or MOYCORE_FILES_NEEDS_VM where that
// task cannot write the file's volume (the VM's own mounts, and the internal
// flash, which no task with its stack in PSRAM writes: the whole write is
// then the console's task's); and on the console's task again
// moycore_files_write_end, handed the bytes' answer, is write's answer.
#define MOYCORE_FILES_NEEDS_VM 1
#define MOYCORE_FILES_PART 512
int32_t moycore_files_write_begin(struct moycore_files *s, const char *path, size_t n,
                                  uint32_t len, char *part, size_t cap);
int32_t moycore_files_write_bytes(const char *part, const uint8_t *data, uint32_t len);
int32_t moycore_files_write_end(struct moycore_files *s, const char *path, size_t n,
                                int32_t wrote);
int32_t moycore_files_erase(struct moycore_files *s, const char *path, size_t n);
int32_t moycore_files_list(struct moycore_files *s, const char *prefix, size_t n,
                           uint32_t index, uint8_t *dst, uint32_t cap);

// Whether `path`, a declared one, has a written copy on the medium: 1, 0
// where the medium says there is none, -1 where it will not say.
int moycore_files_there(struct moycore_files *s, const char *path, size_t n);

// A cart's sheet out of its .moygfx file at `path` (moy_codec.h's
// moy_sheet_hex) into `pix`, a MOY_SHEET_W x MOY_SHEET_H sheet of `cap`
// bytes, inside the bus gate: the rows read, or -1 when the file does not
// read (`pix` as it was).
int moycore_files_sheet(const char *path, uint8_t *pix, size_t cap);

// THE RUN'S WORLD. A Lua or compiled run reads its own from its cart's folder
// `dir`, as it reads its sheet, where nothing of the console holds it (the
// Editor's map, flags and scenes are built only where it opens them:
// runtime/editors/project_store.py's `world_deferred`).
//   moycore_files_world   run `c`'s pmem from pmem.bin (moy_pmem.h; all zero
//                         with none) and, with `world`, its map from
//                         map.moymap into cells of its own
//                         (moycore_run_own_map; moy_codec.h's moy_map_head
//                         and moy_map_hex, MOYCORE_MAP_W x MOYCORE_MAP_H
//                         where the text has no head, and with no file) and
//                         its tile flags from flags.moyflags (moy_flags_hex;
//                         all zero with none or a file that is something
//                         else): 0, or -1 with no memory for the map. Before
//                         the run's VM opens: the p8 machine seeds from them.
//   moycore_files_scenes  its scenes, each scenes/<name>.moyscene in the
//                         cart's order (moy_cat.h's entry: the manifest's,
//                         then the folder's), handed to the current run
//                         (moycore_lua_scene_put): 0, or -1 when one would
//                         not go. After the VM opens, before the load.
// Each file is read inside the bus gate, and a volume that raised is no file.
#define MOYCORE_MAP_W 20
#define MOYCORE_MAP_H 15
int moycore_files_world(moycore_run_t *c, const char *dir, int world);
// The tile flags of the cart in folder `dir`, out of its flags.moyflags
// (moy_flags_hex) into `flags`, `cap` bytes zeroed first: 1 for a file that
// read, 0 for none (all zero). What the world reads, and a Python run's and
// the Editor's flag table where a lean load left the text in the folder.
int moycore_files_flags(const char *dir, uint8_t *flags, size_t cap);
int moycore_files_scenes(const char *dir);
// The browser's keeper (moycore_wasm.c): whether a write of `len` bytes is
// refused for room, and a write ('p') or an erase ('d') of `path` logged for
// the cart whose files are kept in `keep_dir`. Weak: none in a build without
// it.
int moycore_keep_refuses(uint32_t len);
void moycore_keep_log(char op, const char *keep_dir, const char *path);

#endif // MOYCORE_FILES_H
