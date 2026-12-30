// The code area (native/moy_store/code_area.md, #320): installed code, written
// once at install time into the internal store's partition and run in place
// from flash through the mapping the store already reads by.
//
// ONE PARTITION, TWO TENANTS. The "vfs" partition's front is the store's
// LittleFS, which a new store formats to its first MOY_CODE_STEP blocks
// alone and which only ever grows (lfs2_fs_grow), a step at a time as it
// runs out; the blocks past it are the code area, filled from the back in
// extents of whole 4 KB sectors. So the area is whatever the store leaves
// free above THE FLOOR. A board declares an area by its floor (board.toml's
// [store] code_floor_kib); a store an older image formatted fills the
// partition: it has no code area, and every cart runs its code the way it
// did.
//
// AN EXTENT is one install of one cart's code: a 128-byte header at its first
// sector, then its payload at MOY_CODE_PAYLOAD. The header is programmed once,
// after the payload, with a CRC over itself; two words after it are
// programmed later, each only ever from erased (all ones) to its value, which
// NOR flash takes without an erase: COMMIT once the payload and the header
// are down, DEAD when the extent is dropped. An extent is
//   live     header valid, committed, not dead;
//   pending  header valid, not committed: a put cut short, free space;
//   dead     dropped: free space once no running cart pins it.
// There is no index: the area is its headers, walked from the boundary up.
//
// THE BOUNDARY. LittleFS takes the area's free bottom when it runs out of
// room (moy_code_room, on a littlefs call's NOSPC, which the store retries).
// Data wins over code: an extent nobody pins is a cache of code its cart's
// folder still holds, so LittleFS growing into it drops it, and the cart
// copies it in again at its next start, or runs it from the folder when there
// is no room. The boundary moves back only at the mount (moy_code_give, THE
// GIVE-BACK).
//
// THE FLOOR. LittleFS never grows into the area's last MOY_CODE_FLOOR_KIB
// (board.toml's [store] code_floor_kib; the area's last sector at least):
// a store that would need to answers NOSPC, the store-full notice, so the
// code its services and carts run in place always has that room.
//
// Every call here is made under the store's lock (moy_vol.h, THE STORE'S
// LOCK), which the module's verbs and the store's littlefs calls take.

#ifndef MOY_CODE_H
#define MOY_CODE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_code_uses.h"

#include "lib/littlefs/lfs2.h"
#ifdef MOY_STORE_MICROPYTHON
#include "py/mpconfig.h"
#endif

// The area builds with MicroPython's LittleFS (moy_code.c); the store's
// sanitizer and fuzz builds take littlefs bare, with no area to grow into.
#if defined(MOY_STORE_MICROPYTHON) && MICROPY_VFS_LFS2
#define MOY_CODE_AREA 1
#else
#define MOY_CODE_AREA 0
#endif

#define MOY_CODE_SECTOR   4096u
// A new store's LittleFS, in blocks, and the least it grows by: one growth
// is a superblock commit, and a store being filled asks again every block.
#define MOY_CODE_STEP     64u
#ifndef MOY_CODE_FLOOR_KIB
#define MOY_CODE_FLOOR_KIB 0               // THE FLOOR; 0: the board has no area
#endif
#define MOY_CODE_MAGIC    0x43594f4du      // "MOYC", little-endian
#define MOY_CODE_VERSION  1u
#define MOY_CODE_KEY_MAX  96u
#define MOY_CODE_COMMIT_AT 128u            // the commit word's offset
#define MOY_CODE_DEAD_AT  132u             // the dead word's
#define MOY_CODE_PAYLOAD  256u             // where the payload starts
#define MOY_CODE_PAGE     0x10000u         // an MMU page: what a place's page_at aligns to
#define MOY_CODE_NO_PAGE  0xffffffffu      // a place that aligns nothing
#define MOY_CODE_COMMITTED 0x0d0e0d0eu
#define MOY_CODE_PINS     16               // extents running carts hold at once
#define MOY_CODE_HELD     64               // extents run since the reset

// The kinds of code an extent holds. Python's is a ROMFS image (MicroPython's
// extmod/vfs_rom.c) of a compiled cart's .mpy files. Lua's is one chunk the
// release dumped stripped and aligned for a load in place (LUA_DUMP_FIXED,
// native/moy_lua/lua/MODIFICATIONS.md), its Ed25519 signature after it: the
// writer commits it only when the signature verifies under the image's key
// (MOY_CODE_LUA_PUB), since a crafted Lua chunk escapes Lua's sandbox. The
// compiled tier's is one signed module file whole (native/moy_wasm/README.md,
// "Provenance"): the writer commits it only when the tier's own admission
// passes it, read where it was written, with no consent (moy_code_admit_aot),
// since a module is native code trusted by its signature alone. A C module's
// (native/moy_elf/moy_xip.h) is one signed module file whole, committed only
// when the native tier's admission passes it the same way
// (moy_code_admit_elf): its signature with no consent, the loader's verdict
// and its in-place table.
#define MOY_CODE_KIND_PYTHON 1u
#define MOY_CODE_KIND_LUA 2u
#define MOY_CODE_KIND_AOT 3u
#define MOY_CODE_KIND_ELF 4u
#define MOY_CODE_SIG_N 64u                 // an Ed25519 signature's bytes

typedef struct {
    uint32_t magic;
    uint8_t version, kind, key_n, pad;      // pad: a Lua extent's 1, its image tried
    uint32_t sectors;                       // the extent's length, header included
    uint32_t size;                          // the payload's bytes
    uint32_t seq;                           // install order, area-wide
    uint32_t sig;                           // the installed files' signature
    char key[MOY_CODE_KEY_MAX];             // the cart's identity
    uint32_t crc;                           // crc32 of every byte above
} moy_code_head_t;

typedef struct {
    uint32_t at;                            // the extent's offset in the partition
    const moy_code_head_t *head;            // through the mapping
    bool pinned;                            // a running cart's
    bool held;                              // run since the reset, or running: its sectors stay
} moy_code_ext_t;

// The area as the store's volume has it: false when there is none (no
// mounted kernel volume, a store an older image formatted to the partition's
// end, or a partition the mapping does not reach). `lo` and `hi` are byte
// offsets in the store's partition, or past its end for an area of its own.
// The area's last sector is never LittleFS's (moy_code_room), so a store made
// with an area keeps one however full it grows.
bool moy_code_area(uint32_t *lo, uint32_t *hi);

// Whether the store has an area, its volume mounted first where nothing has
// yet (the recovery floor's update runs with no VM): what an image's layout
// adds to its partition table's (native/moy_net/moy_ota.h, THE LAYOUT).
bool moy_code_exists(void);

// Each live extent, bottom up, to `fn`; stops at a nonzero return.
int moy_code_each(int (*fn)(void *ctx, const moy_code_ext_t *x), void *ctx);

// One cart's code put down whole: a new extent, erased, written and
// committed. Its offset, or a negative errno (MP_ENOSPC: no free run fits).
int32_t moy_code_put(uint8_t kind, const char *key, size_t key_n, uint32_t sig,
                     const uint8_t *data, size_t n);

// ...the same, its payload the file at `path` (any volume the store reads),
// streamed in without a copy in RAM: the writer a board with no room for a
// chunk in its heap takes. A Lua extent whose signature does not verify is
// never committed: -MP_EACCES. A Lua chunk's image is built after the images
// of the extents `after[0..nafter)` (MOY_CODE_AFTER at most; those that have
// one that holds): its service's scripts loaded before it, in order, whose
// strings it then refers to instead of holding its own copies.
int32_t moy_code_put_file(uint8_t kind, const char *key, size_t key_n, uint32_t sig,
                          const char *path, const uint32_t *after, int nafter);

// One piece of a payload: `n` bytes at `data`, or, where `path` is set, the
// file at `path`, read a piece at a time (moy_code_put_parts sets `n` to its
// size).
typedef struct {
    const uint8_t *data;
    size_t n;
    const char *path;
} moy_code_part_t;

// ...the same, its payload `parts` end to end (put_file's streaming): a
// ROMFS image's records and the files they hold, with no image in RAM.
int32_t moy_code_put_parts(uint8_t kind, const char *key, size_t key_n, uint32_t sig,
                           moy_code_part_t *parts, size_t n_parts,
                           const uint32_t *after, int nafter);

// THE STATES' USES. A Lua state that loads a chunk where it lies, or holds
// its image, points into the extent (its functions' code, an image's
// Protos and strings, and the strings of the images it was built after)
// until the state closes, and nothing does after: Lua copies out nothing it
// keeps past its close. So a state's extents are a use each, recorded in
// the state's own `moy_code_uses_t` and given back together once it has
// closed (moy_code_uses_end), as a compiled or C module's run gives its one
// back (moy_code_done); an extent with no use left is the cache an
// install's eviction may take. With no record (NULL), or with the record or
// the runs' table full, the extent is held until the reset instead. The
// record and moy_code_uses_end are moy_code_uses.h's.

// A live Lua extent's chunk, where it lies: its bytes without the signature,
// the extent kept for the state `u` records (THE STATES' USES). False for any
// other extent, or when it can be neither used nor held.
bool moy_code_chunk(uint32_t at, const uint8_t **p, size_t *n, moy_code_uses_t *u);

// A live Lua extent's image of its chunk (native/moy_lua/lua/lrom.h: the
// chunk's functions whole, built by the one writer beside the chunk for the
// address it lies at, after the images of the extents its put named), kept
// for the state `u` records with the extent and the extents of the images
// it was built after (THE STATES' USES):
// MOY_CODE_IMAGE_OK and `*img`, else NONE (the chunk can have none) or STALE
// (one made by another VM, for another address, before images were made, or
// after an image that is no longer live or no longer the same: a put of the
// same chunk makes it again). Given `after` (non-NULL), it is also STALE when
// it was built after any other images than those of the extents
// `after[0..nafter)` that have one that holds, in that order.
enum { MOY_CODE_IMAGE_OK = 0, MOY_CODE_IMAGE_NONE = 1, MOY_CODE_IMAGE_STALE = -1 };
#define MOY_CODE_AFTER 3                    // images one is built after: lrom.h's LUAI_MAXROM - 1
int moy_code_image(uint32_t at, const uint32_t *after, int nafter, const void **img,
                   moy_code_uses_t *u);

// The compiled tier's admission of an AOT payload `p..p+n` (modmoy_wasm.c):
// true when its signature verifies under the image's keys. Weak: an image
// without the tier commits no AOT extent.
bool moy_code_admit_aot(const uint8_t *p, size_t n);

// THE COMPILED TIER'S CODE IN PLACE. A live AOT extent's module file where it
// lies, held for the session that runs it (the runtime's text pointers point
// into it until the module unloads) until moy_code_done gives that use
// back, its execution range's instruction-cache lines dropped (a program
// of the flash invalidates only the data bus's). False for any other extent,
// for a payload the MMU does not resolve to flash, when MOY_CODE_PINS
// extents are in use already, and on a host, which executes nothing in
// place. The address is the data bus's: the S3's runtime fetches through
// its I-bus alias itself (WAMR's os_get_ibus_mirror), a P4 at the address.
bool moy_code_aot(uint32_t at, const uint8_t **p, size_t *n);

// The run whose module moy_code_aot or moy_code_elf answered at `p`
// unloaded it: its use of the extent goes, and with the last one the extent
// is held no longer, so an install's eviction may take it.
void moy_code_done(const uint8_t *p);

// The native tier's admission of a C module's payload `p..p+n`
// (native/moy_elf/modmoy_xip.c): true when its signature verifies under the
// image's keys, with no consent, and it passes the loader's verdict and has
// an in-place table. Weak: an image without the tier commits no ELF extent.
bool moy_code_admit_elf(const uint8_t *p, size_t n);

// A C MODULE IN PLACE. A live ELF extent's module file where it lies (the
// data bus's address), held for the run that starts it (its text, and the
// GOT its start fills, point into it until the module unloads) until
// moy_code_done gives that use back, and `*exec` the address its
// first byte executes at, the instruction cache's lines over it dropped: on
// an ESP32-C3 or S3 the instruction bus's alias of the same flash page, on a
// P4 the address itself, and 0 on a host, which executes nothing (its bytes
// are still answered, for the start's table to be filled and read). False
// for any other extent, for a payload the MMU does not resolve to flash, and
// when MOY_CODE_PINS extents are in use already.
bool moy_code_elf(uint32_t at, const uint8_t **p, size_t *n, uintptr_t *exec);

// The extent at `at` dropped (0), or a negative errno.
int moy_code_drop(uint32_t at);

// The identity a cart's file is filed under: its folder and its name
// ("doom.moy/main.esp32s3.f2.aot"), which code_area.forget drops by the
// folder. False for a path that has none or one past MOY_CODE_KEY_MAX.
bool moy_code_key_of(const char *path, char *key, size_t *key_n);

// A cart's file in the area: the live extent of `kind` filed under `key`
// with `sig` and `size`, written from `part` first where there is none (the
// oldest extent no run holds evicted while no run fits), and the key's other
// extents of that kind, its older versions, then dropped. Its offset; 0 for
// none with `part` NULL (a question that writes nothing), or a negative
// errno (a put's: MP_ENOSPC, MP_EACCES for a payload its tier refuses).
// A new extent is placed so that its payload's byte `page_at` starts a
// flash MMU page (MOY_CODE_PAGE), which costs up to a page less a sector of
// free space below it, where page_at lies a whole number of sectors short of
// a page boundary from the partition's start (an S3 module's text,
// native/moy_elf/moy_xip.h, THE POOL); MOY_CODE_NO_PAGE places it anywhere.
int32_t moy_code_place(uint8_t kind, const char *key, size_t key_n, uint32_t sig, uint32_t size,
                       moy_code_part_t *part, uint32_t page_at);

// The oldest live extent the boot does not hold, dropped: what a put that
// found no room makes before it tries again. False when there is none.
bool moy_code_evict(void);
// A Lua script's signed chunk as a state loads it (code_area.md section 5,
// #320): the offset of the live Lua extent filed under `key` ("<cart id>/<script>")
// holding the chunk at `path` (the script's `x.luac`, its name the signature's
// last four bytes), its image built after those of the extents `after` names
// (MOY_CODE_AFTER at most) -- written there first where it is not, an extent
// of `key` holding other bytes dropped once the new one is down, and a full
// area dropping its oldest extent neither held nor in `after` until it fits.
// 0 where it cannot be: no area, no chunk, no room, or a signature the
// image's key refuses. Its caller's script is then read as its text.
uint32_t moy_code_lua(const char *key, size_t key_n, const char *path, const uint32_t *after,
                      int nafter);
// Every signed chunk of the Lua cart in `folder` written into the area, in
// each order its states load them (moy_cat_lua_order), at its install: the
// number of scripts that run in place, 0 with no area.
int moy_code_lua_install(const char *folder);

// A running cart's hold on its extent. Pinning also holds it until the next
// reset, unpinned and dropped alike: MicroPython keeps names and strings it
// read from the mapped bytes for the whole boot, so neither a put nor
// LittleFS's growth takes a held extent's sectors. -MP_ENOMEM when that many
// extents are held already: the cart's code is then read into RAM instead.
int moy_code_pin(uint32_t at, bool on);

// Every pin and hold let go: the medium was mounted afresh (the host's
// kvol_load; a board's reset clears them with its RAM).
void moy_code_reset(void);

// Whether `p..p+n` lies inside the area's mapping: the bytes stay put.
bool moy_code_mapped(const void *p, size_t n);

// MACHINE CODE IN PLACE. MicroPython's loader offers each native Python
// function whose bytes it reads in place (MP_PLAT_EXEC_ROM, a board's
// mpconfigboard.h; tools/patch_native_in_place.py) here: the address its code
// executes at, or NULL for the loader to copy it into executable RAM as it
// does any other. It answers an address only for code `code..code+n` that
// is 4-byte aligned and whole inside the payload of a committed Python extent
// the boot holds (a running cart's pin holds it until the reset) and that the
// MMU resolves to flash, so the instruction bus runs only what the one writer
// put down. On an ESP32-S3 the address is the I-bus alias of the same flash
// page (one MMU table serves both buses: no page is mapped for it), its
// I-cache lines dropped first; on a P4 it is the address itself (one bus;
// the loader's assign drops the I-cache lines, tools/patch_native_code_icache.py);
// a host executes nothing in place.
const void *moy_code_exec(const void *code, size_t n);

#if MOY_CODE_AREA
// The kernel volume's blocks LittleFS may still take: its own free ones plus
// the area's up to the lowest extent in use, those below it a cache a write
// drops (THE BOUNDARY). `used` is lfs2_fs_size's.
uint32_t moy_code_free_blocks(lfs2_t *l, uint32_t used);
// ...and the volume's size as the store reports it: every block LittleFS
// has or may still take, short of THE FLOOR and of the lowest extent in use.
uint32_t moy_code_size_blocks(lfs2_t *l);

// Room for the kernel's LittleFS after a call answered NOSPC: grows it over
// the area's free bottom, dropping the unheld extents in its way, and never
// into THE FLOOR. True when it grew, and the call may be made
// again. False for any other instance.
bool moy_code_room(lfs2_t *l);
// The same before a call needs it, over room no extent stands in.
bool moy_code_room_idle(lfs2_t *l);

// The store's littlefs calls that may run out of room, each made again after
// the area gave room (moy_code_room). A write that ran out part-way goes on
// from where it stopped; a sync that did is made again once its file's
// error flag is cleared, which only the out-of-room answer leaves set.
lfs2_ssize_t moy_lfs_write(lfs2_t *l, lfs2_file_t *f, const void *buf, lfs2_size_t n);
int moy_lfs_sync(lfs2_t *l, lfs2_file_t *f);
int moy_lfs_close(lfs2_t *l, lfs2_file_t *f);

// THE GIVE-BACK (code_area.md section 1, "Giving the area back"): at the
// mount, a store that grew and was emptied since gives the blocks it no
// longer needs back to the area. Its one check on a boot with nothing to give
// is the root's stamp (MOY_CODE_GIVE_ATTR): the block count at which the
// store was last found with nothing to give, cleared once the removals of a
// boot free a step (moy_lfs_remove). With no stamp for its count, the store
// is measured (a traversal); when it would gain a step at least, every file
// with a block at or past the new count is rewritten below it and every
// metadata pair compacted below it (the medium refuses an erase past it:
// moy_kvol_ceiling, which littlefs takes as a bad block and allocates past),
// then one superblock commit lowers the count. Each step is littlefs's own
// atomic commit, so a cut anywhere leaves every file whole, and the next
// mount goes on. Nothing runs with a file open. `l` must be the kernel's.
void moy_code_give(lfs2_t *l);
#define MOY_CODE_GIVE_ATTR 0x67u
// What the last give-back did: `state` 0 nothing (no area, nothing a step
// could gain at its size, or the stamp matched), 1 measured and stamped, 2
// gave back, or a negative littlefs error it stopped at; the block counts
// before and after, the blocks used, the files rewritten and their blocks,
// the passes that compacted every metadata pair, and its milliseconds.
typedef struct {
    int32_t state;
    uint32_t before, after, used, files, blocks, gcs, ms;
} moy_code_given_t;
const moy_code_given_t *moy_code_given(void);
// lfs2_remove, counting what it frees towards clearing the stamp.
int moy_lfs_remove(lfs2_t *l, const char *path);
#else
static inline uint32_t moy_code_free_blocks(lfs2_t *l, uint32_t used) {
    return used < l->block_count ? l->block_count - used : 0;
}
static inline bool moy_code_room(lfs2_t *l) {
    (void)l;
    return false;
}
#define moy_code_room_idle moy_code_room
#define moy_lfs_write lfs2_file_write
#define moy_lfs_sync lfs2_file_sync
#define moy_lfs_close lfs2_file_close
#define moy_lfs_remove lfs2_remove
#endif
#define MOY_LFS_ROOM(l, call) __extension__({ int r_; \
    while ((r_ = (call)) == LFS2_ERR_NOSPC && moy_code_room(l)) { } r_; })

// The raw medium under the kernel's volume (moy_kvfs.c): its mapping, its
// blocks, and programs and erases outside littlefs, at offsets inside the
// store's blocks.
typedef struct {
    lfs2_t *lfs;                            // the mounted instance
    const uint8_t *map;                     // the partition through the cache
    uint32_t mapped;                        // how much of it, from its start
    uint32_t blocks;                        // the partition's
} moy_kvol_raw_t;
bool moy_kvol_raw(moy_kvol_raw_t *out);
// The kernel's volume, mounted at the first ask on a board: false where it
// is not (no partition, a store that does not mount, an image with none).
bool moy_kvol_up(void);
int moy_kvol_prog(uint32_t at, const void *buf, uint32_t n);
int moy_kvol_erase(uint32_t at, uint32_t n);
// The give-back's ceiling (moy_code_give): littlefs's erases of a block at or
// past `block` answer LFS2_ERR_CORRUPT, a bad block it allocates past; 0
// lifts it.
void moy_kvol_ceiling(uint32_t block);

#endif
