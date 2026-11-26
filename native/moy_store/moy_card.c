// The card volume, owned (native/moy_store/moy_vol.h):
// the store's own FATFS over a native block device with a read cache, which
// Python mounts at /sd, so VfsFat and the store share one instance and every
// sector FatFS is handed comes through here.
//
// The instance (an fs_user_mount_t, the VfsFat object) and the cache live in
// PSRAM, outside the gc heap: a VM stop leaves them. The block device is
// NATIVE (MP_BLOCKDEV_FLAG_NATIVE): FatFS's reads and writes reach the C below
// with no VM call. Its sectors come from the card driver: moy_sd's
// moy_sd_card_io on a board (the T-Deck's card attached to the panel's host,
// the Guition S3's on its own SPI3, the P4s' on SDMMC slot 0), or, on the
// host, a Python object with moy_sd's read/write verbs, which is how
// tests/test_store_on_vfs.py drives it.
//
// The cache is the T-Deck's (dev 638661e), in C under every board's card:
// moy_cache.h, with its zero runs over the mounted volume's clusters.

#include "moy_kmem.h"

#include <stdlib.h>
#include <string.h>

#include "py/mperrno.h"
#include "py/objarray.h"
#include "py/runtime.h"

#if MICROPY_VFS_FAT
#ifndef FFCONF_H
#define FFCONF_H "lib/oofatfs/ffconf.h"
#endif
#include "extmod/vfs.h"
#include "extmod/vfs_fat.h"

#include "moy_cache.h"
#include "moy_vol.h"

#if MOY_VOL_FAT_WEAK
#pragma weak f_mount
#endif

#define SECTOR MOY_CACHE_SECTOR
#define SLOTS MOY_CACHE_SLOTS

// The card driver on a board, where the image takes one (native/moy_sd/
// moy_sd.h): its bring-up and its sectors, over SPI on the S3s and the SDMMC
// host on the P4s.
#if __has_include("moy_sd.h")
#include "moy_sd.h"
#else
int moy_sd_card_io(uint32_t start, uint8_t *buf, uint32_t count, int write);
int moy_sd_card_up(uint32_t *sectors, const char **what);
#endif
#pragma weak moy_sd_card_io
#pragma weak moy_sd_card_up

typedef struct {
    fs_user_mount_t *vfs;
    uint32_t base;              // the volume's first sector on the card (GPT_FIND)
    uint32_t sectors;           // the volume's
    uint32_t total;             // the card's
    moy_cache_t cache;
    int held;                   // lent out whole (USB mass storage): no mount
} card_t;

// In PSRAM with the rest of the volume, made at the first call: the card adds
// nothing to internal SRAM.
static card_t *card_p;
#define card (*card_p)

void *moy_store_raw_alloc(size_t n);
static int card_mount(uint32_t sectors);
static int card_hold(int on);

MP_REGISTER_ROOT_POINTER(mp_obj_t moy_store_card_driver);

#if defined(__unix__) && !defined(__EMSCRIPTEN__)
// The unix port's native card: sectors in RAM, for the tests of a task that
// works the card with no VM (card_ram).
#define MOY_CARD_RAM 1
static uint8_t *s_ram;
static uint32_t s_ram_sectors;
#endif

static int io(void *ctx, uint32_t start, uint8_t *buf, uint32_t n, int write) {
    (void)ctx;
    start += card.base;
    mp_obj_t drv = MP_STATE_VM(moy_store_card_driver);
    if (drv == MP_OBJ_NULL || drv == mp_const_none) {
        #if MOY_CARD_RAM
        if (s_ram != NULL) {
            if (start + n > s_ram_sectors) {
                return MP_EIO;
            }
            uint8_t *at = s_ram + (size_t)start * SECTOR;
            memcpy(write ? at : buf, write ? buf : at, (size_t)n * SECTOR);
            return 0;
        }
        #endif
        if (moy_sd_card_io == NULL) {
            return MP_ENODEV;
        }
        return moy_sd_card_io(start, buf, n, write) == 0 ? 0 : MP_EIO;
    }
    mp_obj_t args[3] = {
        mp_obj_new_int_from_uint(start),
        mp_obj_new_memoryview('B' | MP_OBJ_ARRAY_TYPECODE_FLAG_RW, n * SECTOR, buf),
        mp_obj_new_int_from_uint(n),
    };
    mp_obj_t fn = mp_load_attr(drv, write ? MP_QSTR_write : MP_QSTR_read);
    mp_call_function_n_kw(fn, 3, 0, args);
    return 0;
}

static int need_card(void) {
    if (card_p == NULL) {
        card_p = moy_store_raw_alloc(sizeof(card_t));
        if (card_p == NULL) {
            return 0;
        }
        memset(card_p, 0, sizeof(card_t));
        card.cache.io = io;
        moy_cache_drop_all(&card.cache);
    }
    return 1;
}

static mp_uint_t card_read(uint8_t *buf, uint32_t block, uint32_t n) {
    moy_store_tick();
    int rc = moy_cache_read(&card.cache, buf, block, n);
    return rc == MOY_CACHE_ESTALE ? MP_EIO : rc;
}

static mp_uint_t card_write(const uint8_t *buf, uint32_t block, uint32_t n) {
    moy_store_tick();
    return moy_cache_write(&card.cache, buf, block, n);
}

static mp_obj_t card_count(mp_obj_t self) {
    (void)self;
    return mp_obj_new_int_from_uint(card.sectors);
}
static MP_DEFINE_CONST_FUN_OBJ_1(card_count_obj, card_count);

// How the running VM started (native/moy_kernel): weak, so an image without
// the kernel (the host, the unix port) never returns.
#include "moy_kernel.h"
#pragma weak moy_kernel_start

// The card's FATFS while it is mounted, or NULL: what the store resolves
// "/sd" to while no VM runs (modmoy_store.c's moy_vol_at), and what the next
// VM mounts again.
void *moy_store_card_fatfs(void) {
    if (card_p == NULL || card.vfs == NULL || card.vfs->fatfs.fs_type == 0) {
        return NULL;
    }
    return &card.vfs->fatfs;
}

// The store's FATFS mounted over the card's `sectors`, with no VM: 0, or an
// errno value. A second call drops the cache and mounts the same instance
// again (a card may have changed).
// The card's FATFS while it is mounted and its sectors come from the board's
// driver (no Python object between FatFS and the card): the one FAT instance
// a task other than the VM's may work (moy_vol.h, THE VOLUME TABLE).
static int card_native(void) {
    mp_obj_t drv = MP_STATE_VM(moy_store_card_driver);
    return drv == MP_OBJ_NULL || drv == mp_const_none;
}

void *moy_store_card_native(void) {
    return card_native() ? moy_store_card_fatfs() : NULL;
}

int moy_store_card_mount(uint32_t sectors) {
    moy_store_lock();
    int rc = card_mount(sectors);
    moy_store_unlock();
    return rc;
}

// GPT_FIND: a card partitioned GPT (a protective MBR, its one entry of type
// 0xEE) holds its volume in a partition oofatfs cannot find, so the volume is
// its first partition whose first sector is a FAT or exFAT boot sector, and
// every sector FatFS asks for is that far into the card. A card with an MBR
// or none reads as it is, from sector 0. 0 with *base and *n, or -1 for no
// such partition (the mount then fails as it would have).
static uint32_t le32(const uint8_t *p) {
    return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static int boot_sector(const uint8_t *s) {
    return s[510] == 0x55 && s[511] == 0xAA
           && (memcmp(s + 3, "EXFAT   ", 8) == 0 || memcmp(s + 54, "FAT", 3) == 0
               || memcmp(s + 82, "FAT32", 5) == 0);
}

// `s` is two sectors of scratch (the cache's slots, before the cache is used).
static int gpt_find(uint32_t sectors, uint8_t *s, uint32_t *base, uint32_t *n) {
    *base = 0;
    *n = sectors;
    if (io(NULL, 0, s, 1, 0) != 0 || s[510] != 0x55 || s[511] != 0xAA || s[450] != 0xEE) {
        return 0;
    }
    if (io(NULL, 1, s, 1, 0) != 0 || memcmp(s, "EFI PART", 8) != 0) {
        return 0;
    }
    uint32_t at = le32(s + 72), count = le32(s + 80), size = le32(s + 84);
    if (size < 128 || size > SECTOR || SECTOR % size != 0 || count > 256) {
        return -1;
    }
    for (uint32_t i = 0; i < count; i++) {
        uint32_t per = SECTOR / size;
        if (i % per == 0 && io(NULL, at + i / per, s, 1, 0) != 0) {
            return -1;
        }
        const uint8_t *e = s + (i % per) * size;
        static const uint8_t none[16];
        if (memcmp(e, none, 16) == 0 || le32(e + 36) != 0 || le32(e + 44) != 0) {
            continue;                   // unused, or past what 32-bit sectors reach
        }
        uint32_t first = le32(e + 32), last = le32(e + 40);
        if (first == 0 || last < first || last >= sectors) {
            continue;
        }
        if (io(NULL, first, s + SECTOR, 1, 0) == 0 && boot_sector(s + SECTOR)) {
            *base = first;
            *n = last - first + 1;
            return 0;
        }
    }
    return -1;
}

static int card_mount(uint32_t sectors) {
    if (!need_card()) {
        return MP_ENOMEM;
    }
    if (card.held) {
        return MP_EBUSY;
    }
    if (card.vfs == NULL) {
        card.vfs = moy_store_raw_alloc(sizeof(fs_user_mount_t));
        card.cache.slots = moy_store_raw_alloc((size_t)SLOTS * SECTOR);
        uint8_t *zeros = moy_store_raw_alloc((size_t)MOY_CACHE_RUN * SECTOR);
        if (card.vfs == NULL || card.cache.slots == NULL || zeros == NULL) {
            return MP_ENOMEM;
        }
        memset(zeros, 0, (size_t)MOY_CACHE_RUN * SECTOR);
        card.cache.zeros = zeros;
    }
    fs_user_mount_t *v = card.vfs;
    memset(v, 0, sizeof *v);
    v->base.type = &mp_fat_vfs_type;
    v->blockdev.flags = MP_BLOCKDEV_FLAG_NATIVE;
    v->blockdev.block_size = SECTOR;
    v->blockdev.readblocks[0] = MP_OBJ_FROM_PTR(&card_count_obj);     // present
    v->blockdev.readblocks[2] = (mp_obj_t)(uintptr_t)card_read;
    v->blockdev.writeblocks[0] = MP_OBJ_FROM_PTR(&card_count_obj);    // writable
    v->blockdev.writeblocks[2] = (mp_obj_t)(uintptr_t)card_write;
    v->blockdev.u.old.count[0] = MP_OBJ_FROM_PTR(&card_count_obj);
    v->blockdev.u.old.count[1] = MP_OBJ_FROM_PTR(v);
    v->fatfs.drv = v;
    card.base = 0;
    card.total = sectors;
    gpt_find(sectors, card.cache.slots, &card.base, &sectors);
    card.sectors = sectors;
    moy_cache_drop_all(&card.cache);
    card.cache.every = 0;
    moy_vol_table_drop(&v->fatfs);
    moy_vol_fat_lockable(card_native() ? &v->fatfs : NULL);
    FRESULT res = f_mount(&v->fatfs);
    if (res != FR_OK) {
        return fresult_to_errno_table[res];
    }
    card.cache.base = (uint32_t)v->fatfs.database;
    card.cache.every = v->fatfs.csize;
    if (card_native()) {
        moy_vol_table_set("/sd", MOY_VOL_KIND_FAT, &v->fatfs);
    }
    return 0;
}

// THE HOLD: the card lent out whole, to a computer over USB mass storage
// (native/moy_usbdisk), with the store closed. Holding answers EBUSY while
// the volume is still in the VFS mount table (VfsFat's umount keeps its FATFS
// mounted, so Python unmounts it first: runtime/system/usb_drive.py), then
// puts the cache's held zero run on the card and closes the FATFS (every
// operation FatFS finishes has synced its window). While held every mount
// answers EBUSY, the kernel's (a VM start, the recovery floor) and Python's
// alike, and the store resolves /sd to nothing (moy_store_card_fatfs).
// Letting go drops the cache: the computer may have written any sector.
int moy_store_card_hold(int on) {
    if (!need_card()) {
        return MP_ENOMEM;
    }
    moy_store_lock();
    int rc = card_hold(on);
    moy_store_unlock();
    return rc;
}

static int card_hold(int on) {
    if (on && card.vfs != NULL) {
        for (mp_vfs_mount_t *m = MP_STATE_VM(vfs_mount_table); m != NULL; m = m->next) {
            if (m->obj == MP_OBJ_FROM_PTR(card.vfs)) {
                return MP_EBUSY;
            }
        }
        if (card.vfs->fatfs.fs_type != 0) {
            if (moy_cache_flush(&card.cache) != 0) {
                return MP_EIO;
            }
            card.vfs->fatfs.fs_type = 0;
        }
        moy_vol_table_drop(&card.vfs->fatfs);
    }
    card.held = on != 0;
    moy_cache_drop_all(&card.cache);
    return 0;
}

int moy_store_card_held(void) {
    return card_p != NULL && card.held;
}

// The board's card brought up and mounted with no VM, for the kernel (the
// recovery floor's shell, docs/os_2026-11/system.md §2), over the same C the
// console's Python calls (`moy_sd.up()`, `moy_store.card(sectors)`): 0 when
// the volume is mounted (already, or now), else an error with the step in
// `*what`. On the T-Deck the panel must be up first: the card rides its bus.
int moy_store_card_up(const char **what) {
    *what = "";
    if (moy_store_card_fatfs() != NULL) {
        return 0;
    }
    if (moy_sd_card_up == NULL) {
        *what = "no card";
        return MP_ENODEV;
    }
    uint32_t sectors;
    int err = moy_sd_card_up(&sectors, what);
    if (err != 0) {
        return err;
    }
    *what = "mount";
    return moy_store_card_mount(sectors);
}

// card(sectors, driver=None) -> the volume, a VfsFat to vfs.mount: the store's
// FATFS mounted over the card (moy_store_card_mount). Except at a RETURN start
// (docs/history/kernel_cartpath_2026-10.md section 5.4): the volume the kernel
// held open through the VM's stop is handed over as it is, the card
// untouched, because a failed remount on the Guition S3 stays failed until a
// reboot.
static mp_obj_t mod_card(size_t n_args, const mp_obj_t *args) {
    uint32_t sectors = (uint32_t)mp_obj_get_int(args[0]);
    if (!need_card()) {
        mp_raise_type(&mp_type_MemoryError);
    }
    MP_STATE_VM(moy_store_card_driver) = n_args > 1 ? args[1] : mp_const_none;
    if (moy_kernel_start != NULL && moy_kernel_start() == 1 && n_args < 2
        && moy_store_card_fatfs() != NULL && card.total == sectors) {
        return MP_OBJ_FROM_PTR(card.vfs);
    }
    int rc = moy_store_card_mount(sectors);
    if (rc == MP_ENOMEM) {
        mp_raise_type(&mp_type_MemoryError);
    }
    if (rc != 0) {
        mp_raise_OSError(rc);
    }
    return MP_OBJ_FROM_PTR(card.vfs);
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_store_card_obj, 1, 2, mod_card);

#if MOY_CARD_RAM
// card_ram(sectors) -> the volume: the card over a native RAM medium of
// `sectors`, formatted FAT and mounted (the unix port's, for the tests).
static mp_obj_t mod_card_ram(mp_obj_t sectors_in) {
    uint32_t sectors = (uint32_t)mp_obj_get_int(sectors_in);
    if (!need_card()) {
        mp_raise_type(&mp_type_MemoryError);
    }
    if (s_ram == NULL || s_ram_sectors != sectors) {
        free(s_ram);
        s_ram = moy_kalloc(sectors * SECTOR, MOY_KMEM_LIBC | MOY_KMEM_ZERO);
        s_ram_sectors = s_ram != NULL ? sectors : 0;
        if (s_ram == NULL) {
            mp_raise_type(&mp_type_MemoryError);
        }
    }
    MP_STATE_VM(moy_store_card_driver) = mp_const_none;
    int rc = moy_store_card_mount(sectors);
    if (rc != 0) {
        static uint8_t work[FF_MAX_SS];
        moy_store_lock();
        FRESULT r = f_mkfs(&card.vfs->fatfs, FM_FAT | FM_SFD, 0, work, sizeof work);
        moy_store_unlock();
        rc = r == FR_OK ? moy_store_card_mount(sectors) : fresult_to_errno_table[r];
    }
    if (rc != 0) {
        mp_raise_OSError(rc);
    }
    return MP_OBJ_FROM_PTR(card.vfs);
}
MP_DEFINE_CONST_FUN_OBJ_1(moy_store_card_ram_obj, mod_card_ram);
#endif

// card_hold(on) -> None: the hold (moy_store_card_hold), raising
// OSError(EBUSY) while the volume is mounted; card_hold() -> whether held.
static mp_obj_t mod_card_hold(size_t n_args, const mp_obj_t *args) {
    if (n_args == 0) {
        return mp_obj_new_bool(moy_store_card_held());
    }
    int rc = moy_store_card_hold(mp_obj_is_true(args[0]));
    if (rc == MP_ENOMEM) {
        mp_raise_type(&mp_type_MemoryError);
    }
    if (rc != 0) {
        mp_raise_OSError(rc);
    }
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_store_card_hold_obj, 0, 1, mod_card_hold);

// card_stats(check=None, skip_drop=None) -> (reads, hits, handed, stale):
// what the card was asked for, what the cache answered, the sectors FatFS
// was handed and the hits a check found stale; the switches are the tests'.
static mp_obj_t mod_card_stats(size_t n_args, const mp_obj_t *args) {
    if (!need_card()) {
        mp_raise_type(&mp_type_MemoryError);
    }
    if (n_args > 0 && args[0] != mp_const_none) {
        card.cache.check = mp_obj_is_true(args[0]);
    }
    if (n_args > 1 && args[1] != mp_const_none) {
        card.cache.skip_drop = mp_obj_is_true(args[1]);
    }
    mp_obj_t t[4] = { mp_obj_new_int_from_uint(card.cache.reads), mp_obj_new_int_from_uint(card.cache.hits),
                      mp_obj_new_int_from_uint(card.cache.handed), mp_obj_new_int_from_uint(card.cache.stale) };
    return mp_obj_new_tuple(4, t);
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_store_card_stats_obj, 0, 2, mod_card_stats);

#endif // MICROPY_VFS_FAT
