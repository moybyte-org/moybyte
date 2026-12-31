// The internal flash volume, the kernel's (docs/history/kernel_survival_2026-10.md
// section 6.6, native/moy_store/moy_vol.h): one lfs2_t over the
// "vfs" partition with C callbacks over esp_partition, its config and caches
// in kernel memory, mounted at the kernel's first ask and kept across every
// VM. Python reaches it through `KVfs`, a VFS type of the kernel's that the
// VM's start mounts at "/" in place of the port's `_boot.py` (which would mount
// a VfsLfs2 of its own over the same flash). The kernel formats an erased
// partition itself; one that holds something else and does not mount is the
// port's again, _boot.py and its inisetup included. The store's C (moy_vol)
// resolves "/" to this instance, never a borrowed one.
//
// KVfs is modelled on MicroPython's own littlefs VFS (extmod/vfs_lfsx.c and
// vfs_lfsx_file.c, MIT): the same methods, the same errors, the same on-disk
// shape -- 4 KB blocks, 32-byte reads and programs, a 128-byte cache, and each
// file's mtime as attribute 1 (nanoseconds since 1970, little-endian) -- so a
// store written by either reads whole on the other. What differs is ownership:
// the instance is not the VM's, and a VM's open files and listings are gc
// objects linked into it, so a new VM starts by unlinking whatever the last
// one left (its sweep closes them first; this is the guard).
//
// Two media: the "vfs" partition on a board, and on the unix port a RAM image
// (MOY_KVFS_RAM_BLOCKS blocks) the host's tests format, fill and read back
// through VfsLfs2 (tests/test_store_on_vfs.py). An image with no littlefs, or
// neither medium (the browser's), compiles this file to nothing.

#include "moy_cold.h"
#include "py/mpconfig.h"
#if MICROPY_VFS_LFS2
#if defined(__has_include) && __has_include("esp_partition.h")
#define MOY_KVFS 1
#define MOY_KVFS_FLASH 1
#elif defined(__unix__) && !defined(__EMSCRIPTEN__)
#define MOY_KVFS 1
#define MOY_KVFS_FLASH 0
#define MOY_KVFS_RAM_BLOCKS 4096
#endif
#endif

#if defined(MOY_KVFS)

#include <stdlib.h>
#include <string.h>

#include "moy_kmem.h"

#if MOY_KVFS_FLASH
#include <stdio.h>
#include "esp_cpu.h"
#include "esp_memory_utils.h"
#include "esp_partition.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_timer.h"
#include "moy_vol.h"
#endif
#include "extmod/vfs.h"
#include "lib/littlefs/lfs2.h"
#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/stream.h"
#include "shared/timeutils/timeutils.h"

#define KV_READ 32
#define KV_PROG 32
#define KV_LOOKAHEAD 32                 // where there is no map of the whole volume (kvol_new)
#define KV_CACHE 128                    // MIN(block, 4 * MAX(read, prog)), VfsLfs2's
#define KV_ATTR_MTIME 1

// Each littlefs call under the store's lock (native/moy_store/moy_vol.h, THE
// STORE'S LOCK): the instance is the kernel's, and a program's task works it too.
#include "moy_vol.h"
#include "moy_plog.h"
#include "moy_code.h"
#define KL(call) __extension__({ moy_store_lock(); __typeof__(call) r_ = (call); \
    moy_store_unlock(); r_; })

typedef struct {
    #if MOY_KVFS_FLASH
    const esp_partition_t *part;
    const uint8_t *map;                 // the partition through the cache, or NULL
    uint32_t mapped;                    // how much of it, from its start
    #else
    uint8_t *ram;
    #endif
    struct lfs2_config cfg;
    uint32_t blocks;                    // the medium's; LittleFS's own is lfs.block_count
    uint8_t *ahead;                     // a bit a block (ERASED AHEAD), or NULL
    lfs2_t lfs;
    uint8_t read[KV_CACHE], prog[KV_CACHE], look[KV_LOOKAHEAD];
    int err;                            // the mount's, 0 when it holds
} kvol_t;

// ERASED AHEAD. A save into this volume erases a block for nearly every 4 KB,
// and an erase stands both cores still for frames. So after one, as many of the
// blocks littlefs takes next as it took are erased while nobody would feel it
// (moy_save.c, THE LAST JOB), and littlefs's own erase of one is passed over.
// They stay littlefs's free blocks: nothing is held back from a full store.
// Only a block this boot erased and nothing has programmed since counts, never
// one that reads blank, as one does whose erase the power cut.
//
// THE WEAR: what a boot leaves ready the next one erases again, so a boot that
// saved costs the flash at most one save's erases more, KV_AHEAD of them, over
// all of littlefs's free blocks in turn; one that did not save costs none. A
// note of the ready blocks kept across the power would save those, and an
// image that does not know it would write past it: a block trusted wrongly is
// a file's bytes lost (declined 2026-12-29).
#if !MOY_KVFS_FLASH || CONFIG_SPIRAM
#define KV_AHEAD 96                     // a 128 KB file's save takes some 80
static uint32_t s_took;                 // blocks taken since the last were made ready
#endif

static kvol_t *s_kv;
static uint32_t s_ceiling;              // moy_kvol_ceiling's block, 0 none

#ifdef KV_AHEAD
static bool ahead_has(const kvol_t *k, uint32_t b) {
    return k->ahead != NULL && ((k->ahead[b / 8u] >> (b % 8u)) & 1u);
}
#endif

// `n` blocks from `b` are programmed, or somebody else's.
static void ahead_spent(const kvol_t *k, uint32_t b, uint32_t n) {
    for (uint32_t e = b + n; k->ahead != NULL && b < e; b++) {
        k->ahead[b / 8u] &= (uint8_t)~(1u << (b % 8u));
    }
}

#if MOY_KVFS_FLASH
// A read through the cache where the partition is mapped (kvol_new): an
// esp_partition_read turns the cache off on both cores and stalls the other
// core for every call, however few its bytes, and littlefs reads a metadata
// log in calls of tens of bytes, hundreds of them a lookup. The SPI flash driver
// invalidates the mapped pages a program or an erase touches, so a read
// after a write reads what it wrote.
static int kv_read(const struct lfs2_config *c, lfs2_block_t b, lfs2_off_t off, void *buf,
                   lfs2_size_t n) {
    const kvol_t *k = c->context;
    moy_store_tick();
    uint32_t at = b * c->block_size + off;
    if (at + n <= k->mapped) {
        memcpy(buf, k->map + at, n);
        return 0;
    }
    return esp_partition_read(k->part, at, buf, n) == ESP_OK ? 0 : LFS2_ERR_IO;
}

// THE FEEDER PAUSES FOR A WRITE. An internal-flash program or erase turns the
// cache off on both cores, so a panel feeder mid-frame on core 0 would stall
// with bands half-queued. The task that kicks frames waits out the frame in
// flight first (moy_flush_kdrain), which leaves the feeder idle on its
// semaphore for the write's whole span: the next frame is kicked only after
// it. Any other task has a frame kicked beside it, so it takes the feeder's
// band-gap gate too, for one program or erase (moy_flush.h). It waits out the
// frame in flight before each: the feeder stands aside while the gate is
// wanted, and a file's writes want it hundreds of times on end. moy_flush
// is the S3 boards' (weak: a P4 has no feeder; its DSI DMA scans without the
// cache).
#if __has_include("moy_flush.h")
#include "moy_flush.h"
#else
bool moy_flush_kdrain(void);
bool moy_flush_gate_open(void);
void moy_flush_gate_take(void);
void moy_flush_gate_give(void);
#endif
bool moy_link_match(void);
#pragma weak moy_link_match
bool moy_loop_glass_still(void);
#pragma weak moy_loop_glass_still
#pragma weak moy_flush_kdrain
#pragma weak moy_flush_gate_open
#pragma weak moy_flush_gate_take
#pragma weak moy_flush_gate_give

// A WRITE NEEDS AN INTERNAL STACK. A program or an erase turns the cache off,
// and a task running on a PSRAM stack then aborts in the flash driver
// (spi_flash's assert). Such a task (the web server's, the saver's;
// native/moy_kernel/moy_tasks.h) hands each program and each erase to the esp_timer task,
// whose stack is internal and which every board runs anyway (FreeRTOS's own
// timer task is linked by nothing here), and waits for it: the file's work
// stays its own, and no frame of the VM's carries it. The other timers wait
// the op out, as all code in flash does. No timer's callback may want the
// store. A chip with no PSRAM has no such task and carries none of this.
typedef struct {
    const esp_partition_t *part;
    uint32_t at, n;
    const void *buf;                // NULL: an erase
    esp_err_t err;
} raw_t;

static void raw_run(raw_t *r) {
    r->err = r->buf != NULL ? esp_partition_write(r->part, r->at, r->buf, r->n)
             : esp_partition_erase_range(r->part, r->at, r->n);
}

#if CONFIG_SPIRAM
static SemaphoreHandle_t s_raw_done;
static moy_mutex_t s_raw_one = MOY_MUTEX_INIT;      // one handed over at a time

static raw_t *s_raw;                // the one handed over
static esp_timer_handle_t s_raw_timer;

static void raw_handed(void *arg) {
    (void)arg;
    raw_run(s_raw);
    xSemaphoreGive(s_raw_done);
}

// The timer is a block of internal SRAM for good, so it is made with the
// volume, at the boot, where it parts no free space.
static void raw_ready(void) {
    static StaticSemaphore_t done;
    if (s_raw_timer == NULL) {
        s_raw_done = xSemaphoreCreateBinaryStatic(&done);
        const esp_timer_create_args_t a = {.callback = raw_handed, .name = "moy_flash"};
        (void)esp_timer_create(&a, &s_raw_timer);
    }
}
#endif

#if CONFIG_SPIRAM
// What a task beside the game rests after its ops: as long as they took, and
// twice that while a match is played over the link (moy_link.h), for both
// cores stand still in one. In whole ticks, so short programs add up first,
// and never with the feeder's gate kept (`now` false). With the glass still
// it rests nothing, nor while the VM waits for it. The saver writes for the
// kid at that glass, whose next tap may come in the middle: it rests always.
static void raw_rest(uint32_t us, bool now) {
    static volatile uint32_t owed;
    if (!moy_store_is_saver() && moy_loop_glass_still != NULL && moy_loop_glass_still()) {
        return;
    }
    uint32_t all = __atomic_add_fetch(&owed, moy_link_match != NULL && moy_link_match() ? 2u * us : us,
                                      __ATOMIC_RELAXED);
    if (now && all >= 10000u) {
        __atomic_sub_fetch(&owed, all, __ATOMIC_RELAXED);
        for (TickType_t t = moy_ticks_by((all < 200000u ? all : 200000u) / 1000u);
             t > 0 && !moy_store_vm_waits(); t--) {
            vTaskDelay(1);
        }
    }
}
#endif

#if CONFIG_SPIRAM
// A FILE'S WRITES SHARE THE FEEDER'S GAP. Each wait for the gate is a wait for
// the bands in flight, longer than a short program. A task under the store's
// lock keeps the gate for the ops that follow, for GAP_US from its take, and
// gives it back when it lets the lock go (moy_store_unlock), whatever came of
// them. The gate is taken before s_raw_one, by everybody: its keeper takes
// that one again for each op.
#define GAP_US 8000u
static bool s_gap;                  // kept, by the store's lock's holder
static uint32_t s_gap_at;

void moy_kvfs_raw_gap_end(void) {
    if (s_gap) {
        s_gap = false;
        moy_flush_gate_give();
    }
}

static bool gap_take(void) {
    bool keep = moy_store_lock_depth() > 0;
    if (!keep || !s_gap) {
        moy_flush_gate_take();
        if (keep) {
            s_gap = true;
            s_gap_at = (uint32_t)moy_now_us();
        }
    }
    return keep;
}
#endif

int moy_kvfs_raw(const void *part, uint32_t at, const void *buf, uint32_t n) {
    raw_t r = { part, at, n, buf, ESP_FAIL };
#if CONFIG_SPIRAM && defined(MOY_SAVE_HUSH_MS)
    while (moy_store_is_saver() && moy_store_hushed()) {    // moy_vol.h, THE HUSH
        moy_kvfs_raw_gap_end();         // the frames meanwhile want the feeder
        vTaskDelay(1);
    }
#endif
    // The game's own task waits its frame out; any other takes the feeder's
    // gate, between two bands of whatever frame is going out.
    bool gate = !moy_store_on_vm() && moy_flush_gate_open != NULL && moy_flush_gate_open();
    if (!gate && moy_flush_kdrain != NULL) {
        moy_flush_kdrain();
    }
#if CONFIG_SPIRAM
    bool handed = esp_ptr_external_ram((const void *)esp_cpu_get_sp());
    if (!handed && !gate) {
        raw_run(&r);
        return r.err == ESP_OK ? 0 : -MP_EIO;
    }
    bool kept = gate && gap_take();
    moy_mutex_lock(&s_raw_one);
    uint32_t from = (uint32_t)moy_now_us();
    if (!handed) {
        raw_run(&r);
    } else {
        s_raw = &r;
        if (s_raw_timer != NULL && esp_timer_start_once(s_raw_timer, 0) == ESP_OK) {
            xSemaphoreTake(s_raw_done, portMAX_DELAY);
        }
    }
    uint32_t now = (uint32_t)moy_now_us();
    moy_mutex_unlock(&s_raw_one);
    if (gate) {
        if (!kept) {
            moy_flush_gate_give();
        } else if (now - s_gap_at >= GAP_US) {
            moy_kvfs_raw_gap_end();
        }
        raw_rest(now - from, !kept || !s_gap);
    }
#else
    (void)gate;                         // no board without PSRAM has a feeder
    raw_run(&r);
#endif
    return r.err == ESP_OK ? 0 : -MP_EIO;
}

static int kv_prog(const struct lfs2_config *c, lfs2_block_t b, lfs2_off_t off,
                   const void *buf, lfs2_size_t n) {
    const kvol_t *k = c->context;
    ahead_spent(k, b, 1u);
    moy_store_tick();
    return moy_kvfs_raw(k->part, b * c->block_size + off, buf, n) == 0 ? 0 : LFS2_ERR_IO;
}

static int block_erase(const kvol_t *k, lfs2_block_t b) {
    moy_store_tick();
    return moy_kvfs_raw(k->part, b * 4096u, NULL, 4096u) == 0 ? 0 : LFS2_ERR_IO;
}
#else
static int kv_read(const struct lfs2_config *c, lfs2_block_t b, lfs2_off_t off, void *buf,
                   lfs2_size_t n) {
    const kvol_t *k = c->context;
    moy_store_tick();
    memcpy(buf, k->ram + b * c->block_size + off, n);
    return 0;
}

static void nor_prog(uint8_t *d, const uint8_t *s, uint32_t n) {
    for (uint32_t i = 0; i < n; i++) {      // NOR: a program only clears bits
        d[i] &= s[i];
    }
}

// THE CUT: the host's power loss at a write (moy_kvol_ram_cut). The write
// numbered `s_cut` goes down half, and none after it does.
static int32_t s_cut = -1;
static uint32_t s_writes, s_erases;

static bool kv_cut(uint32_t *n) {
    uint32_t at = s_writes++;
    if (s_cut < 0 || at < (uint32_t)s_cut) {
        return false;
    }
    *n = at == (uint32_t)s_cut ? *n / 2u : 0u;
    return true;
}

static int kv_prog(const struct lfs2_config *c, lfs2_block_t b, lfs2_off_t off,
                   const void *buf, lfs2_size_t n) {
    const kvol_t *k = c->context;
    ahead_spent(k, b, 1u);
    moy_store_tick();
    uint32_t m = n;
    bool cut = kv_cut(&m);
    nor_prog(k->ram + b * c->block_size + off, buf, m);
    return cut ? LFS2_ERR_IO : 0;
}

static int block_erase(const kvol_t *k, lfs2_block_t b) {
    uint32_t m = 4096u;
    moy_store_tick();
    s_erases++;
    bool cut = kv_cut(&m);
    memset(k->ram + b * 4096u, 0xff, m);
    return cut ? LFS2_ERR_IO : 0;
}
#endif

static int kv_erase(const struct lfs2_config *c, lfs2_block_t b) {
    const kvol_t *k = c->context;
    if (s_ceiling != 0u && b >= s_ceiling) {
        return LFS2_ERR_CORRUPT;            // the give-back's ceiling (moy_kvol_ceiling)
    }
    #ifdef KV_AHEAD
    s_took += k->ahead != NULL && s_took < KV_AHEAD;
    if (ahead_has(k, b)) {
        return 0;
    }
    #endif
    return block_erase(k, b);
}

#ifdef KV_AHEAD
// The next of the `most` blocks littlefs takes from here on that is not erased
// yet: free by its own scan (lfs2_alloc_scan), whose bits before `next` are
// handed out. `ready` counts those that are. Under the lock.
static bool ahead_next(const kvol_t *k, uint32_t most, lfs2_block_t *b, uint32_t *ready) {
    const lfs2_t *l = &k->lfs;
    *ready = 0;
    for (lfs2_block_t i = l->lookahead.next; i < l->lookahead.size && *ready < most; i++) {
        *b = (l->lookahead.start + i) % l->block_count;
        if ((l->lookahead.buffer[i / 8u] >> (i % 8u)) & 1u || (s_ceiling != 0u && *b >= s_ceiling)) {
            continue;
        }
        if (!ahead_has(k, *b)) {
            return true;
        }
        ++*ready;
    }
    return false;
}

// Whether a file is open to be read alone. littlefs counts the blocks of one
// replaced or removed since as free, and its reader reads on in them until
// they are taken: none is erased under it.
static bool ahead_read(const kvol_t *k) {
    for (const lfs2_file_t *f = (const lfs2_file_t *)k->lfs.mlist; f != NULL; f = f->next) {
        if (f->type == LFS2_TYPE_REG && (f->flags & LFS2_O_WRONLY) == 0) {
            return true;
        }
    }
    return false;
}

// littlefs's scan made anew from where it stands: of the free blocks the last
// one found, fewer can be left than are wanted.
// lfs2_fs_gc without its compaction, which writes.
static bool ahead_scan(kvol_t *k) {
    if (k->lfs.lookahead.next == 0u && k->lfs.lookahead.size != 0u) {
        return false;                   // nothing taken since the last
    }
    lfs2_size_t thresh = k->cfg.compact_thresh;
    k->cfg.compact_thresh = k->cfg.block_size;
    k->lfs.lookahead.size = 0;
    int rc = lfs2_fs_gc(&k->lfs);
    k->cfg.compact_thresh = thresh;
    return rc == 0;
}

int moy_kvol_ahead(void) {
    int rc = 0;
    uint32_t ready;
    lfs2_block_t b;
    moy_store_lock();
    moy_store_refill(true);
    kvol_t *k = s_kv;
    if (s_took != 0u && k != NULL && k->ahead != NULL && k->err == 0 && !ahead_read(k)) {
        bool found = ahead_next(k, s_took, &b, &ready);
        if (!found && ready < s_took && ahead_scan(k)) {
            found = ahead_next(k, s_took, &b, &ready);
        }
        // Fewer free than were taken: the next save would have the volume grow
        // in its midst. Below a step alone, what the give-back leaves free: the
        // next boot has nothing to give back for this.
        if (!found && ready < s_took && ready < MOY_CODE_STEP && moy_code_room_idle(&k->lfs)
            && ahead_scan(k)) {
            found = ahead_next(k, s_took, &b, &ready);
        }
        if (!found) {
            s_took = 0;
        } else if (block_erase(k, b) == 0) {
            k->ahead[b / 8u] |= (uint8_t)(1u << (b % 8u));
            rc = 1;
        } else {
            s_took = 0;                 // flash that does not erase: the next save asks again
        }
    }
    moy_store_refill(false);
    moy_store_unlock();
    return rc;
}

bool moy_kvol_wants(void) {
    return s_took != 0u;
}

int moy_kvol_ready(void) {
    uint32_t ready = 0;
    lfs2_block_t b;
    moy_store_lock();
    if (s_kv != NULL && s_kv->ahead != NULL && s_kv->err == 0) {
        ahead_next(s_kv, KV_AHEAD, &b, &ready);
    }
    moy_store_unlock();
    return (int)ready;
}
#else
int moy_kvol_ahead(void) {
    return 0;
}

bool moy_kvol_wants(void) {
    return false;
}

int moy_kvol_ready(void) {
    return 0;
}
#endif

static int kv_sync(const struct lfs2_config *c) {
    (void)c;
    return 0;
}

#if MOY_KVFS_FLASH
// THE WINDOW: how far into the flash the cache reads. A 24-bit address
// reaches the first 16 MB, the bootloader's default; a bootloader built with
// CONFIG_BOOTLOADER_CACHE_32BIT_ADDR_QUAD_FLASH (the 32 MB Waveshare P4's)
// sets the cache's reads to 32-bit addresses, and then the whole chip maps.
// The register is the answer, not the image's config: an image that takes
// the option over the air onto an older bootloader would read the 16 MB
// below for every address past the line.
#if CONFIG_BOOTLOADER_CACHE_32BIT_ADDR_QUAD_FLASH
#include "soc/spi_mem_c_reg.h"
#endif
static uint32_t kv_window(void) {
    #if CONFIG_BOOTLOADER_CACHE_32BIT_ADDR_QUAD_FLASH
    if (REG_GET_FIELD(SPI_MEM_C_USER1_REG, SPI_MEM_C_USR_ADDR_BITLEN) == 31u) {
        return 0xffffffffu;
    }
    #endif
    return 0x1000000u;
}
#endif

// A rename between folders that the power cut is finished here: until the
// next write littlefs reads past it and past the name that follows it in the
// folder. Best effort; nothing is written where nothing was cut.
static int kv_mount(kvol_t *k) {
    int rc = lfs2_mount(&k->lfs, &k->cfg);
    if (rc == 0) {
        lfs2_fs_mkconsistent(&k->lfs);
    }
    return rc;
}

// A read past the map turns the cache off too, and has no task to go to.
bool moy_kvol_tasks(void) {
    #if MOY_KVFS_FLASH && CONFIG_SPIRAM
    return s_kv != NULL && s_kv->mapped == s_kv->part->size && s_raw_timer != NULL;
    #else
    return false;
    #endif
}

// The kernel's instance, mounted at the first ask: the lfs2_t, or NULL.
static kvol_t *kvol_new(void) {
    #if MOY_KVFS_FLASH
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
                                                        ESP_PARTITION_SUBTYPE_ANY, "vfs");
    if (p == NULL) {
        return NULL;
    }
    kvol_t *k = moy_kalloc(sizeof(kvol_t), MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
    if (k == NULL) {
        return NULL;
    }
    k->part = p;
    #if CONFIG_SPIRAM
    raw_ready();
    #endif
    // Mapped for its reads (kv_read), as far as the cache reaches (THE
    // WINDOW); read by esp_partition_read past that, or where the MMU has no
    // room for it.
    uint32_t window = kv_window();
    uint32_t n = p->size;
    if (p->address + n > window) {
        n = p->address < window ? window - (uint32_t)p->address : 0u;
    }
    esp_partition_mmap_handle_t handle;
    const void *map;
    if (n > 0u && esp_partition_mmap(p, 0, n, ESP_PARTITION_MMAP_DATA, &map, &handle) == ESP_OK) {
        k->map = map;
        k->mapped = n;
    }
    uint32_t blocks = p->size / 4096;
    #else
    kvol_t *k = moy_kalloc(sizeof(kvol_t), MOY_LIFE_KEPT, MOY_KMEM_LIBC | MOY_KMEM_ZERO);
    uint32_t blocks = MOY_KVFS_RAM_BLOCKS;
    if (k == NULL || (k->ram = moy_kalloc(blocks * 4096u, MOY_LIFE_KEPT, MOY_KMEM_LIBC)) == NULL) {
        moy_kfree(k);
        return NULL;
    }
    memset(k->ram, 0xff, blocks * 4096u);
    #endif
    struct lfs2_config *c = &k->cfg;
    c->context = k;
    c->read = kv_read;
    c->prog = kv_prog;
    c->erase = kv_erase;
    c->sync = kv_sync;
    c->read_size = KV_READ;
    c->prog_size = KV_PROG;
    c->block_size = 4096;
    c->block_count = 0;                 // the superblock's (kv_mount)
    k->blocks = blocks;
    c->block_cycles = 100;
    c->cache_size = KV_CACHE;
    c->lookahead_size = KV_LOOKAHEAD;
    c->read_buffer = k->read;
    c->prog_buffer = k->prog;
    c->lookahead_buffer = k->look;
    #ifdef KV_AHEAD
    // littlefs's map of the free blocks beside it, over the whole volume: with
    // a part of one, where that part is nearly full, a save looks through every
    // file again for a few blocks, and as few could be erased ahead.
    uint32_t whole = (blocks + 63u) / 64u * 8u;
    k->ahead = moy_kalloc(2u * whole, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_LIBC | MOY_KMEM_ZERO);
    if (k->ahead != NULL) {
        c->lookahead_size = whole;
        c->lookahead_buffer = k->ahead + whole;
    }
    #endif
    return k;
}

#if MOY_KVFS_FLASH
// Whether the partition's first block is erased: the port's inisetup rule for
// a store it may format (check_bootsec). Anything else that does not mount is
// a store somebody wrote, and is never formatted here.
static bool kv_blank(const kvol_t *k) {
    uint32_t buf[16];
    for (uint32_t off = 0; off < k->cfg.block_size; off += sizeof(buf)) {
        if (esp_partition_read(k->part, off, buf, sizeof(buf)) != ESP_OK) {
            return false;
        }
        for (size_t i = 0; i < MP_ARRAY_SIZE(buf); i++) {
            if (buf[i] != 0xffffffffu) {
                return false;
            }
        }
    }
    return true;
}
#endif

// THE BOUNDARY (moy_code.h). On a board with a code area (THE FLOOR) a new
// store's LittleFS takes its first MOY_CODE_STEP blocks alone and the area
// the rest; LittleFS grows over the area as it runs out (moy_code_room). The
// mount reads the count from the superblock, so a store an older image
// formatted to the partition's end mounts whole and has no area.
#if MOY_KVFS_FLASH
static uint32_t kv_first(const kvol_t *k) {
    uint32_t floor = (MOY_CODE_FLOOR_KIB + 3u) / 4u;
    if (floor == 0u || MOY_CODE_STEP + floor >= k->blocks) {
        return k->blocks;                   // no area
    }
    return MOY_CODE_STEP;
}
#endif

// A new LittleFS of `count` blocks: the only call that names a count.
static int kv_format(kvol_t *k, uint32_t count) {
    k->cfg.block_count = count;
    int rc = lfs2_format(&k->lfs, &k->cfg);
    k->cfg.block_count = 0;
    return rc;
}

// The kernel's instance, mounted at the first ask: the lfs2_t, or NULL. An
// erased partition (a cable flash erases the store's first sectors when its
// table moves it) is formatted first, so the first boot mounts the kernel's
// volume as every later one does. A partition that holds something else and
// does not mount is left to the port's _boot.py and inisetup.
lfs2_t *moy_kvol_lfs(void) {
    if (s_kv == NULL) {
        s_kv = kvol_new();
        if (s_kv == NULL) {
            return NULL;
        }
        int rc = KL(kv_mount(s_kv));
        #if MOY_KVFS_FLASH
        if (rc < 0 && kv_blank(s_kv) && KL(kv_format(s_kv, kv_first(s_kv))) == 0) {
            rc = KL(kv_mount(s_kv));
        }
        #endif
        s_kv->err = rc < 0 ? -rc : 0;
        #if MOY_KVFS_FLASH
        if (s_kv->err == 0) {
            #if MOY_CODE_FLOOR_KIB > 0
            KL((moy_code_give(&s_kv->lfs), 0));    // THE GIVE-BACK (moy_code.h)
            #endif
            moy_vol_table_set("/", MOY_VOL_KIND_LFS2, &s_kv->lfs);
            moy_plog_board(&s_kv->lfs);     // the store's pmem log, where the table has one
        }
        #endif
    }
    return s_kv->err == 0 ? &s_kv->lfs : NULL;
}

#if !MOY_KVFS_FLASH
// The host's medium: its image as bytes, a new image (formatted when `img` is
// NULL), mounted again either way, an image with the boot's give-back unless
// `count` is nonzero. 0, or an errno.
static int ram_load(const uint8_t *img, size_t n, uint32_t count);

int moy_kvol_ram_load(const uint8_t *img, size_t n, uint32_t count) {
    moy_store_lock();
    int rc = ram_load(img, n, count);
    moy_store_unlock();
    return rc;
}

static int ram_load(const uint8_t *img, size_t n, uint32_t count) {
    if (s_kv == NULL && (s_kv = kvol_new()) == NULL) {
        return MP_ENOMEM;
    }
    if (s_kv->err == 0) {
        KL(lfs2_unmount(&s_kv->lfs));
    }
    ahead_spent(s_kv, 0u, s_kv->blocks);    // another boot's
    size_t cap = (size_t)MOY_KVFS_RAM_BLOCKS * 4096u;
    if (img != NULL) {
        if (n != cap) {
            return MP_EINVAL;
        }
        memcpy(s_kv->ram, img, n);
    } else {
        memset(s_kv->ram, 0xff, cap);
        KL(kv_format(s_kv, count != 0u && count < MOY_KVFS_RAM_BLOCKS ? count : MOY_KVFS_RAM_BLOCKS));
    }
    moy_code_reset();
    int rc = KL(kv_mount(s_kv));
    s_kv->err = rc < 0 ? -rc : 0;
    if (s_kv->err == 0 && img != NULL && count == 0u) {
        KL((moy_code_give(&s_kv->lfs), 0)); // a boot's mount (moy_code.h, THE GIVE-BACK)
    }
    s_took = 0;
    return s_kv->err;
}

uint32_t moy_kvol_ram_erases(void) {
    return s_erases;
}

int32_t moy_kvol_ram_cut(int32_t at) {
    int32_t n = (int32_t)s_writes;
    s_cut = at;
    s_writes = 0;
    return n;
}

const uint8_t *moy_kvol_ram(size_t *n) {
    *n = s_kv != NULL ? (size_t)MOY_KVFS_RAM_BLOCKS * 4096u : 0;
    return s_kv != NULL ? s_kv->ram : NULL;
}
#endif

// -- KVfs: the VM's view of the kernel's volume ---------------------------------------

typedef struct {
    mp_obj_base_t base;
    lfs2_t *lfs;
    vstr_t cur_dir;
} kvfs_t;

typedef struct {
    mp_obj_base_t base;
    kvfs_t *vfs;                        // NULL once closed
    uint8_t mtime[8];
    lfs2_file_t file;
    struct lfs2_file_config cfg;
    struct lfs2_attr attrs[1];
    uint8_t file_buffer[KV_CACHE];
} kvfs_file_t;

extern const mp_obj_type_t moy_kvfs_type;
#define kvfs_type moy_kvfs_type
static const mp_obj_type_t kvfs_fileio_type;
static const mp_obj_type_t kvfs_textio_type;

static void raise_lfs(int ret) {
    mp_raise_OSError(-ret);
}

static void get_mtime(uint8_t buf[8]) {
    uint64_t ns = timeutils_nanoseconds_since_epoch_to_nanoseconds_since_1970(mp_hal_time_ns());
    for (size_t i = 0; i < 8; ++i) {
        buf[i] = (uint8_t)ns;
        ns >>= 8;
    }
}

static const char *make_path(kvfs_t *self, mp_obj_t path_in) {
    const char *path = mp_obj_str_get_str(path_in);
    if (path[0] != '/') {
        size_t l = vstr_len(&self->cur_dir);
        if (l > 0) {
            vstr_add_str(&self->cur_dir, path);
            path = vstr_null_terminated_str(&self->cur_dir);
            self->cur_dir.len = l;
        }
    }
    return path;
}

// The VM's KVfs over the kernel's instance, or an OSError.
static mp_obj_t kvfs_new(void) {
    lfs2_t *lfs = moy_kvol_lfs();
    if (lfs == NULL) {
        mp_raise_OSError(s_kv != NULL && s_kv->err ? s_kv->err : MP_ENODEV);
    }
    kvfs_t *self = m_new_obj(kvfs_t);
    self->base.type = &kvfs_type;
    self->lfs = lfs;
    vstr_init(&self->cur_dir, 16);
    vstr_add_byte(&self->cur_dir, '/');
    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t kvfs_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw,
                              const mp_obj_t *args) {
    (void)type;
    mp_arg_check_num(n_args, n_kw, 0, 0, false);
    return kvfs_new();
}

// -- files --------------------------------------------------------------------------

static void file_check(kvfs_file_t *f) {
    if (f->vfs == NULL) {
        mp_raise_ValueError(NULL);
    }
}

static mp_obj_t kvfs_open(mp_obj_t self_in, mp_obj_t path_in, mp_obj_t mode_in) {
    kvfs_t *self = MP_OBJ_TO_PTR(self_in);
    int flags = 0;
    const mp_obj_type_t *type = &kvfs_textio_type;
    for (const char *m = mp_obj_str_get_str(mode_in); *m; ++m) {
        int nf = 0;
        switch (*m) {
            case 'r':
                nf = LFS2_O_RDONLY;
                break;
            case 'w':
                nf = LFS2_O_WRONLY | LFS2_O_CREAT | LFS2_O_TRUNC;
                break;
            case 'x':
                nf = LFS2_O_WRONLY | LFS2_O_CREAT | LFS2_O_EXCL;
                break;
            case 'a':
                nf = LFS2_O_WRONLY | LFS2_O_CREAT | LFS2_O_APPEND;
                break;
            case '+':
                flags |= LFS2_O_RDWR;
                break;
            case 'b':
                type = &kvfs_fileio_type;
                break;
            case 't':
                type = &kvfs_textio_type;
                break;
        }
        if (nf) {
            if (flags) {
                mp_raise_ValueError(NULL);
            }
            flags = nf;
        }
    }
    if (flags == 0) {
        flags = LFS2_O_RDONLY;
    }
    kvfs_file_t *o = mp_obj_malloc_with_finaliser(kvfs_file_t, type);
    memset(&o->file, 0, sizeof(o->file));
    memset(&o->cfg, 0, sizeof(o->cfg));
    o->vfs = self;
    o->cfg.buffer = o->file_buffer;
    get_mtime(o->mtime);
    o->attrs[0].type = KV_ATTR_MTIME;
    o->attrs[0].buffer = o->mtime;
    o->attrs[0].size = sizeof(o->mtime);
    o->cfg.attrs = o->attrs;
    o->cfg.attr_count = 1;
    const char *path = make_path(self, path_in);
    int ret = KL(MOY_LFS_ROOM(self->lfs, lfs2_file_opencfg(self->lfs, &o->file, path, flags, &o->cfg)));
    if (ret < 0) {
        o->vfs = NULL;
        raise_lfs(ret);
    }
    return MP_OBJ_FROM_PTR(o);
}
static MP_DEFINE_CONST_FUN_OBJ_3(kvfs_open_obj, kvfs_open);

static mp_uint_t file_read(mp_obj_t self_in, void *buf, mp_uint_t size, int *errcode) {
    kvfs_file_t *self = MP_OBJ_TO_PTR(self_in);
    file_check(self);
    lfs2_ssize_t sz = KL(lfs2_file_read(self->vfs->lfs, &self->file, buf, size));
    if (sz < 0) {
        *errcode = -sz;
        return MP_STREAM_ERROR;
    }
    return (mp_uint_t)sz;
}

static mp_uint_t file_write(mp_obj_t self_in, const void *buf, mp_uint_t size, int *errcode) {
    kvfs_file_t *self = MP_OBJ_TO_PTR(self_in);
    file_check(self);
    get_mtime(self->mtime);
    lfs2_ssize_t sz = KL(moy_lfs_write(self->vfs->lfs, &self->file, buf, size));
    if (sz < 0) {
        *errcode = -sz;
        return MP_STREAM_ERROR;
    }
    return (mp_uint_t)sz;
}

static mp_uint_t file_ioctl(mp_obj_t self_in, mp_uint_t request, uintptr_t arg, int *errcode) {
    kvfs_file_t *self = MP_OBJ_TO_PTR(self_in);
    if (request == MP_STREAM_SEEK) {
        file_check(self);
        struct mp_stream_seek_t *s = (struct mp_stream_seek_t *)arg;
        int res = KL(lfs2_file_seek(self->vfs->lfs, &self->file, s->offset, s->whence));
        if (res >= 0) {
            res = KL(lfs2_file_tell(self->vfs->lfs, &self->file));
        }
        if (res < 0) {
            *errcode = -res;
            return MP_STREAM_ERROR;
        }
        s->offset = res;
        return 0;
    }
    if (request == MP_STREAM_FLUSH) {
        file_check(self);
        int res = KL(moy_lfs_sync(self->vfs->lfs, &self->file));
        if (res < 0) {
            *errcode = -res;
            return MP_STREAM_ERROR;
        }
        return 0;
    }
    if (request == MP_STREAM_CLOSE) {
        if (self->vfs == NULL) {
            return 0;
        }
        int res = KL(moy_lfs_close(self->vfs->lfs, &self->file));
        self->vfs = NULL;
        if (res < 0) {
            *errcode = -res;
            return MP_STREAM_ERROR;
        }
        return 0;
    }
    *errcode = MP_EINVAL;
    return MP_STREAM_ERROR;
}

static void file_print(const mp_print_t *print, mp_obj_t self_in, mp_print_kind_t kind) {
    (void)kind;
    mp_printf(print, "<io.%s>", mp_obj_get_type_str(self_in));
}

static const mp_rom_map_elem_t file_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&mp_stream_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_readinto), MP_ROM_PTR(&mp_stream_readinto_obj) },
    { MP_ROM_QSTR(MP_QSTR_readline), MP_ROM_PTR(&mp_stream_unbuffered_readline_obj) },
    { MP_ROM_QSTR(MP_QSTR_readlines), MP_ROM_PTR(&mp_stream_unbuffered_readlines_obj) },
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&mp_stream_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_flush), MP_ROM_PTR(&mp_stream_flush_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&mp_stream_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_seek), MP_ROM_PTR(&mp_stream_seek_obj) },
    { MP_ROM_QSTR(MP_QSTR_tell), MP_ROM_PTR(&mp_stream_tell_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&mp_stream_close_obj) },
    { MP_ROM_QSTR(MP_QSTR___enter__), MP_ROM_PTR(&mp_identity_obj) },
    { MP_ROM_QSTR(MP_QSTR___exit__), MP_ROM_PTR(&mp_stream___exit___obj) },
};
static MP_DEFINE_CONST_DICT(file_locals, file_locals_table);

static const mp_stream_p_t fileio_stream = {
    .read = file_read,
    .write = file_write,
    .ioctl = file_ioctl,
};

static MP_DEFINE_CONST_OBJ_TYPE(
    kvfs_fileio_type, MP_QSTR_FileIO, MP_TYPE_FLAG_ITER_IS_STREAM,
    print, file_print,
    protocol, &fileio_stream,
    locals_dict, &file_locals);

static const mp_stream_p_t textio_stream = {
    .read = file_read,
    .write = file_write,
    .ioctl = file_ioctl,
    .is_text = true,
};

static MP_DEFINE_CONST_OBJ_TYPE(
    kvfs_textio_type, MP_QSTR_TextIOWrapper, MP_TYPE_FLAG_ITER_IS_STREAM,
    print, file_print,
    protocol, &textio_stream,
    locals_dict, &file_locals);

// -- the folder verbs -----------------------------------------------------------------

typedef struct {
    mp_obj_base_t base;
    mp_fun_1_t iternext;
    mp_fun_1_t finaliser;
    bool is_str;
    kvfs_t *vfs;
    lfs2_dir_t dir;
} kvfs_ilistdir_t;

static mp_obj_t ilistdir_next(mp_obj_t self_in) {
    kvfs_ilistdir_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->vfs == NULL) {
        return MP_OBJ_STOP_ITERATION;
    }
    struct lfs2_info info;
    for (;;) {
        int ret = KL(lfs2_dir_read(self->vfs->lfs, &self->dir, &info));
        if (ret == 0) {
            KL(lfs2_dir_close(self->vfs->lfs, &self->dir));
            self->vfs = NULL;
            return MP_OBJ_STOP_ITERATION;
        }
        if (!(info.name[0] == '.' && (info.name[1] == '\0'
                                      || (info.name[1] == '.' && info.name[2] == '\0')))) {
            break;
        }
    }
    mp_obj_tuple_t *t = MP_OBJ_TO_PTR(mp_obj_new_tuple(4, NULL));
    t->items[0] = self->is_str ? mp_obj_new_str_from_cstr(info.name)
                  : mp_obj_new_bytes((const byte *)info.name, strlen(info.name));
    t->items[1] = MP_OBJ_NEW_SMALL_INT(info.type == LFS2_TYPE_REG ? MP_S_IFREG : MP_S_IFDIR);
    t->items[2] = MP_OBJ_NEW_SMALL_INT(0);
    t->items[3] = MP_OBJ_NEW_SMALL_INT(info.size);
    return MP_OBJ_FROM_PTR(t);
}

static mp_obj_t ilistdir_del(mp_obj_t self_in) {
    kvfs_ilistdir_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->vfs != NULL) {
        KL(lfs2_dir_close(self->vfs->lfs, &self->dir));
        self->vfs = NULL;
    }
    return mp_const_none;
}

static mp_obj_t kvfs_ilistdir(size_t n_args, const mp_obj_t *args) {
    kvfs_t *self = MP_OBJ_TO_PTR(args[0]);
    bool is_str = true;
    const char *path;
    if (n_args == 2) {
        is_str = mp_obj_get_type(args[1]) != &mp_type_bytes;
        path = make_path(self, args[1]);
    } else {
        path = vstr_null_terminated_str(&self->cur_dir);
    }
    kvfs_ilistdir_t *it = mp_obj_malloc_with_finaliser(kvfs_ilistdir_t,
                                                       &mp_type_polymorph_iter_with_finaliser);
    it->iternext = ilistdir_next;
    it->finaliser = ilistdir_del;
    it->is_str = is_str;
    it->vfs = NULL;
    int ret = KL(lfs2_dir_open(self->lfs, &it->dir, path));
    if (ret < 0) {
        raise_lfs(ret);
    }
    it->vfs = self;
    return MP_OBJ_FROM_PTR(it);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(kvfs_ilistdir_obj, 1, 2, kvfs_ilistdir);

static mp_obj_t kvfs_remove(mp_obj_t self_in, mp_obj_t path_in) {
    kvfs_t *self = MP_OBJ_TO_PTR(self_in);
    const char *path = make_path(self, path_in);
    int ret = KL(MOY_LFS_ROOM(self->lfs, moy_lfs_remove(self->lfs, path)));
    if (ret < 0) {
        raise_lfs(ret);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(kvfs_remove_obj, kvfs_remove);

static mp_obj_t kvfs_rename(mp_obj_t self_in, mp_obj_t old_in, mp_obj_t new_in) {
    kvfs_t *self = MP_OBJ_TO_PTR(self_in);
    const char *old = make_path(self, old_in);
    const char *path = mp_obj_str_get_str(new_in);
    vstr_t nu;
    vstr_init(&nu, vstr_len(&self->cur_dir));
    if (path[0] != '/') {
        vstr_add_strn(&nu, vstr_str(&self->cur_dir), vstr_len(&self->cur_dir));
    }
    vstr_add_str(&nu, path);
    const char *to = vstr_null_terminated_str(&nu);
    int ret = KL(MOY_LFS_ROOM(self->lfs, lfs2_rename(self->lfs, old, to)));
    vstr_clear(&nu);
    if (ret < 0) {
        raise_lfs(ret);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(kvfs_rename_obj, kvfs_rename);

static mp_obj_t kvfs_mkdir(mp_obj_t self_in, mp_obj_t path_in) {
    kvfs_t *self = MP_OBJ_TO_PTR(self_in);
    const char *path = make_path(self, path_in);
    int ret = KL(MOY_LFS_ROOM(self->lfs, lfs2_mkdir(self->lfs, path)));
    if (ret < 0) {
        raise_lfs(ret);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(kvfs_mkdir_obj, kvfs_mkdir);

static mp_obj_t kvfs_chdir(mp_obj_t self_in, mp_obj_t path_in) {
    kvfs_t *self = MP_OBJ_TO_PTR(self_in);
    const char *path = make_path(self, path_in);
    if (path[1] != '\0') {
        struct lfs2_info info;
        int ret = KL(lfs2_stat(self->lfs, path, &info));
        if (ret < 0 || info.type != LFS2_TYPE_DIR) {
            mp_raise_OSError(MP_ENOENT);
        }
    }
    if (path == vstr_str(&self->cur_dir)) {
        self->cur_dir.len = strlen(path);
    } else {
        vstr_reset(&self->cur_dir);
        vstr_add_str(&self->cur_dir, path);
    }
    // A trailing '/' outside the root, then "." and ".." and repeated slashes
    // folded out, as VfsLfs2 keeps its working folder.
    if (vstr_len(&self->cur_dir) != 1) {
        vstr_add_byte(&self->cur_dir, '/');
        size_t to = 1, from = 1;
        char *cwd = vstr_str(&self->cur_dir);
        while (from < vstr_len(&self->cur_dir)) {
            for (; from < vstr_len(&self->cur_dir) && cwd[from] == '/'; ++from) {
            }
            if (from > to) {
                vstr_cut_out_bytes(&self->cur_dir, to, from - to);
                from = to;
            }
            for (; from < vstr_len(&self->cur_dir) && cwd[from] != '/'; ++from) {
            }
            if ((from - to) == 1 && cwd[to] == '.') {
                vstr_cut_out_bytes(&self->cur_dir, to, ++from - to);
                from = to;
            } else if ((from - to) == 2 && cwd[to] == '.' && cwd[to + 1] == '.') {
                if (to > 1) {
                    for (--to; to > 1 && cwd[to - 1] != '/'; --to) {
                    }
                }
                vstr_cut_out_bytes(&self->cur_dir, to, ++from - to);
                from = to;
            } else {
                to = ++from;
            }
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(kvfs_chdir_obj, kvfs_chdir);

static mp_obj_t kvfs_getcwd(mp_obj_t self_in) {
    kvfs_t *self = MP_OBJ_TO_PTR(self_in);
    if (vstr_len(&self->cur_dir) == 1) {
        return MP_OBJ_NEW_QSTR(MP_QSTR__slash_);
    }
    return mp_obj_new_str(self->cur_dir.buf, self->cur_dir.len - 1);
}
static MP_DEFINE_CONST_FUN_OBJ_1(kvfs_getcwd_obj, kvfs_getcwd);

static mp_obj_t kvfs_stat(mp_obj_t self_in, mp_obj_t path_in) {
    kvfs_t *self = MP_OBJ_TO_PTR(self_in);
    const char *path = make_path(self, path_in);
    struct lfs2_info info;
    int ret = KL(lfs2_stat(self->lfs, path, &info));
    if (ret < 0) {
        raise_lfs(ret);
    }
    mp_timestamp_t mtime = 0;
    uint8_t b[8];
    if (KL(lfs2_getattr(self->lfs, path, KV_ATTR_MTIME, b, sizeof(b))) == (lfs2_ssize_t)sizeof(b)) {
        uint64_t ns = 0;
        for (size_t i = sizeof(b); i > 0; --i) {
            ns = ns << 8 | b[i - 1];
        }
        mtime = timeutils_seconds_since_epoch_from_nanoseconds_since_1970(ns);
    }
    mp_obj_tuple_t *t = MP_OBJ_TO_PTR(mp_obj_new_tuple(10, NULL));
    t->items[0] = MP_OBJ_NEW_SMALL_INT(info.type == LFS2_TYPE_REG ? MP_S_IFREG : MP_S_IFDIR);
    for (int i = 1; i < 6; i++) {
        t->items[i] = MP_OBJ_NEW_SMALL_INT(0);
    }
    t->items[6] = mp_obj_new_int_from_uint(info.size);
    t->items[7] = timeutils_obj_from_timestamp(mtime);
    t->items[8] = timeutils_obj_from_timestamp(mtime);
    t->items[9] = timeutils_obj_from_timestamp(mtime);
    return MP_OBJ_FROM_PTR(t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(kvfs_stat_obj, kvfs_stat);

// The blocks in use are littlefs's own size of the volume (lfs2_fs_size).
// Its public traverse, which MicroPython's own statvfs counts with, visits
// every folder's pair twice (once as the pair, once as its parent's entry,
// so an orphan stays marked): two blocks too many a folder, which on a
// store of carts was a tenth of the volume reported used that was free, and
// on a full one a count past the volume's size.
static mp_obj_t kvfs_statvfs(mp_obj_t self_in, mp_obj_t path_in) {
    (void)path_in;
    kvfs_t *self = MP_OBJ_TO_PTR(self_in);
    int ret = KL(lfs2_fs_size(self->lfs));
    if (ret < 0) {
        raise_lfs(ret);
    }
    uint32_t used = (uint32_t)ret;
    mp_obj_tuple_t *t = MP_OBJ_TO_PTR(mp_obj_new_tuple(10, NULL));
    t->items[0] = MP_OBJ_NEW_SMALL_INT(self->lfs->cfg->block_size);
    t->items[1] = t->items[0];
    // the volume is every block no installed code holds: LittleFS's own and
    // the code area's free ones, which it takes as it needs them
    t->items[2] = MP_OBJ_NEW_SMALL_INT(KL(moy_code_size_blocks(self->lfs)));
    // a block two files share is counted for each: none free, never fewer
    t->items[3] = MP_OBJ_NEW_SMALL_INT(KL(moy_code_free_blocks(self->lfs, used)));
    t->items[4] = t->items[3];
    for (int i = 5; i < 9; i++) {
        t->items[i] = MP_OBJ_NEW_SMALL_INT(0);
    }
    t->items[9] = MP_OBJ_NEW_SMALL_INT(LFS2_NAME_MAX);
    return MP_OBJ_FROM_PTR(t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(kvfs_statvfs_obj, kvfs_statvfs);

static mp_obj_t kvfs_mount(mp_obj_t self_in, mp_obj_t readonly, mp_obj_t mkfs) {
    (void)self_in, (void)readonly, (void)mkfs;
    return mp_const_none;               // the kernel mounted it; it stays mounted
}
static MP_DEFINE_CONST_FUN_OBJ_3(kvfs_mount_obj, kvfs_mount);

static mp_obj_t kvfs_umount(mp_obj_t self_in) {
    (void)self_in;
    return mp_const_none;               // the VM lets go; the kernel keeps it
}
static MP_DEFINE_CONST_FUN_OBJ_1(kvfs_umount_obj, kvfs_umount);

static const mp_rom_map_elem_t kvfs_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_open), MP_ROM_PTR(&kvfs_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_ilistdir), MP_ROM_PTR(&kvfs_ilistdir_obj) },
    { MP_ROM_QSTR(MP_QSTR_mkdir), MP_ROM_PTR(&kvfs_mkdir_obj) },
    { MP_ROM_QSTR(MP_QSTR_rmdir), MP_ROM_PTR(&kvfs_remove_obj) },
    { MP_ROM_QSTR(MP_QSTR_chdir), MP_ROM_PTR(&kvfs_chdir_obj) },
    { MP_ROM_QSTR(MP_QSTR_getcwd), MP_ROM_PTR(&kvfs_getcwd_obj) },
    { MP_ROM_QSTR(MP_QSTR_remove), MP_ROM_PTR(&kvfs_remove_obj) },
    { MP_ROM_QSTR(MP_QSTR_rename), MP_ROM_PTR(&kvfs_rename_obj) },
    { MP_ROM_QSTR(MP_QSTR_stat), MP_ROM_PTR(&kvfs_stat_obj) },
    { MP_ROM_QSTR(MP_QSTR_statvfs), MP_ROM_PTR(&kvfs_statvfs_obj) },
    { MP_ROM_QSTR(MP_QSTR_mount), MP_ROM_PTR(&kvfs_mount_obj) },
    { MP_ROM_QSTR(MP_QSTR_umount), MP_ROM_PTR(&kvfs_umount_obj) },
};
static MP_DEFINE_CONST_DICT(kvfs_locals, kvfs_locals_table);

static mp_import_stat_t kvfs_import_stat(void *self_in, const char *path) {
    kvfs_t *self = self_in;
    struct lfs2_info info;
    mp_obj_str_t path_obj = { { &mp_type_str }, 0, 0, (const byte *)path };
    path = make_path(self, MP_OBJ_FROM_PTR(&path_obj));
    if (KL(lfs2_stat(self->lfs, path, &info)) == 0) {
        return info.type == LFS2_TYPE_REG ? MP_IMPORT_STAT_FILE : MP_IMPORT_STAT_DIR;
    }
    return MP_IMPORT_STAT_NO_EXIST;
}

static const mp_vfs_proto_t kvfs_proto = {
    .import_stat = kvfs_import_stat,
};

MP_DEFINE_CONST_OBJ_TYPE(
    moy_kvfs_type, MP_QSTR_KVfs, MP_TYPE_FLAG_NONE,
    make_new, kvfs_make_new,
    protocol, &kvfs_proto,
    locals_dict, &kvfs_locals);

// -- the kernel's side -------------------------------------------------------------

// The VM's start: unlink what the last VM left open in the instance (its sweep
// closed its files and listings; a gc object is never trusted across a VM),
// then mount a KVfs at "/". True when it did, and the port's _boot.py is then
// not run.
bool moy_kvol_vm_mount(void) {
    lfs2_t *lfs = moy_kvol_lfs();
    if (lfs == NULL) {
        return false;
    }
    moy_store_lock();
    lfs->mlist = NULL;
    moy_store_unlock();
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_obj_t args[2] = {kvfs_new(), MP_OBJ_NEW_QSTR(MP_QSTR__slash_)};
        mp_call_function_n_kw(MP_OBJ_FROM_PTR(&mp_vfs_mount_obj), 2, 0, args);
        nlr_pop();
        return true;
    }
    return false;
}

// The store's resolve (moy_vol_at): the kernel's lfs2_t when `obj` is a KVfs.
void *moy_kvfs_lfs(mp_obj_t obj) {
    return mp_obj_get_type(obj) == &kvfs_type ? ((kvfs_t *)MP_OBJ_TO_PTR(obj))->lfs : NULL;
}

// (mounted, the mount's error, blocks, block size)
void moy_kvol_state(int *mounted, int *err, uint32_t *blocks, uint32_t *bsize) {
    *mounted = s_kv != NULL && s_kv->err == 0;
    *err = s_kv != NULL ? s_kv->err : MP_ENODEV;
    *blocks = s_kv != NULL && s_kv->err == 0 ? s_kv->lfs.block_count : 0;
    *bsize = s_kv != NULL ? s_kv->cfg.block_size : 0;
}

// The raw medium under the mounted volume, for the code area (moy_code.h).
bool moy_kvol_raw(moy_kvol_raw_t *out) {
    if (s_kv == NULL || s_kv->err != 0) {
        return false;
    }
    out->lfs = &s_kv->lfs;
    out->blocks = s_kv->blocks;
    #if MOY_KVFS_FLASH
    out->map = s_kv->map;
    out->mapped = s_kv->map != NULL ? s_kv->mapped : 0u;
    #else
    out->map = s_kv->ram;
    out->mapped = s_kv->blocks * 4096u;
    #endif
    return true;
}

bool moy_kvol_up(void) {
    #if MOY_KVFS_FLASH
    return moy_kvol_lfs() != NULL;
    #else
    return s_kv != NULL && s_kv->err == 0;
    #endif
}

// The store's medium when [at, at + n) lies in it, or NULL.
#if MOY_KVFS_FLASH
typedef const esp_partition_t *kv_part_t;
#else
typedef uint8_t *kv_part_t;
#endif

static kv_part_t kv_part_of(uint32_t *at, uint32_t n) {
    if (*at > s_kv->blocks * 4096u || n > s_kv->blocks * 4096u - *at) {
        return NULL;
    }
    #if MOY_KVFS_FLASH
    return s_kv->part;
    #else
    return s_kv->ram;
    #endif
}

int moy_kvol_prog(uint32_t at, const void *buf, uint32_t n) {
    kv_part_t part = s_kv != NULL ? kv_part_of(&at, n) : NULL;
    if (part == NULL) {
        return -MP_EINVAL;
    }
    ahead_spent(s_kv, at / 4096u, (at % 4096u + n + 4095u) / 4096u);
    #if MOY_KVFS_FLASH
    moy_store_tick();
    return moy_kvfs_raw(part, at, buf, n);
    #else
    bool cut = kv_cut(&n);
    nor_prog(part + at, buf, n);
    return cut ? -MP_EIO : 0;
    #endif
}

int moy_kvol_erase(uint32_t at, uint32_t n) {
    kv_part_t part = s_kv != NULL && at % 4096u == 0u && n % 4096u == 0u
                     ? kv_part_of(&at, n) : NULL;
    if (part == NULL) {
        return -MP_EINVAL;
    }
    ahead_spent(s_kv, at / 4096u, (at % 4096u + n + 4095u) / 4096u);
    #if MOY_KVFS_FLASH
    moy_store_tick();
    return moy_kvfs_raw(part, at, NULL, n);
    #else
    bool cut = kv_cut(&n);
    memset(part + at, 0xff, n);
    return cut ? -MP_EIO : 0;
    #endif
}

void moy_kvol_ceiling(uint32_t block) {
    s_ceiling = block;
}

#elif MICROPY_VFS_LFS2
// An image with no kernel volume (the browser's) has no code area.
#include "moy_code.h"
bool moy_kvol_raw(moy_kvol_raw_t *out) {
    (void)out;
    return false;
}
bool moy_kvol_up(void) {
    return false;
}
int moy_kvol_prog(uint32_t at, const void *buf, uint32_t n) {
    (void)at, (void)buf, (void)n;
    return -5;
}
int moy_kvol_erase(uint32_t at, uint32_t n) {
    (void)at, (void)n;
    return -5;
}
void moy_kvol_ceiling(uint32_t block) {
    (void)block;
}
#endif
