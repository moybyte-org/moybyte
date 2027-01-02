// moy_store's MicroPython binding: the store's crash-safe write and file verbs
// (moy_fs.h) as the module runtime/carts/moy_fs.py names -- every board, the
// browser and the desktop MicroPython; CPython's face of the same module is
// runtime/host/moy_store_binding.py. Names follow
// moy_fs.py's: publish is its _write_atomic, read_recover its _read_recover,
// claim its _claim_bak, and the plain verbs its _read, _write, _write_bytes,
// _read_bytes, _remove, _mkdir and _exists.
//
// THE BORROW (native/moy_store/moy_vol.h). On the VM's task moy_vol_at
// resolves a path through MicroPython's mount table to the VM's own instance:
// a VfsFat's FATFS, a VfsLfs2's lfs2_t (refused loudly when the private layout
// this file mirrors stops matching), or POSIX under a VfsPosix at "/"; on any
// other task through the volume table, which it fills from that mount table.
// A sector read through a Python block device can raise, so every call runs
// under nlr_push and the store's lock, and an exception closes the files the
// call opened, frees its scratch and lets go of the lock before it goes on. Scratch and the marker cache are PSRAM on a board,
// malloc elsewhere, never the gc heap.

#include "moy_cold.h"
#include "moy_platform.h"
#include "moy_join.h"

#include <stdio.h>
#include <string.h>

#include "py/mperrno.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/mphal.h"
#include "py/parsenum.h"
#include "py/gc.h"
#include "py/stackctrl.h"
#include <math.h>
#include "extmod/vfs.h"

#if MICROPY_VFS_FAT
#ifndef FFCONF_H
#define FFCONF_H "lib/oofatfs/ffconf.h"
#endif
#include "extmod/vfs_fat.h"
#endif
#if MICROPY_VFS_LFS2
#include "lib/littlefs/lfs2.h"
#endif
#if MICROPY_VFS_POSIX
#include "extmod/vfs_posix.h"
#endif

#include "moy_console.h"
#include "moy_kmem.h"

#include "moy_cat.h"
#include "moy_fs.h"
#include "moy_journal.h"
#include "moy_json.h"
#include "moy_load.h"
#include "moy_pack.h"
#include "moy_seed.h"
#include "moy_gone.h"
#include "moy_shelf.h"
#include "moy_removed.h"
#include "moy_plog.h"
#include "moy_pmem.h"
#include "moy_save.h"
#include "moy_sb.h"

// -- the allocator -------------------------------------------------------------
//
// Every block carries a header; a scratch block is also on a list, with the
// task that made it, and an exception frees that task's whole. The list is
// worked under the store's lock: any task allocates.

typedef struct blk {
    struct blk *prev, *next;
    size_t n;
    size_t keep;
    uintptr_t who;
} blk_t;

static blk_t *scratch;
static size_t mem_now, mem_high;

// PSRAM, KEPT: a kept block (a held file, a root, the files table, the log)
// as a scratch one, so only the small ones reach the region (moy_kmem.h).
static void *raw_alloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE | MOY_KMEM_ZERO);
}

// A block outside the gc heap that is never freed: the owned card volume's,
// in the region (moy_kmem.h).
void *moy_store_raw_alloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_BOARD, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE | MOY_KMEM_ZERO);
}

static void raw_free(void *p) {
    moy_kfree(p);
}

static void *alloc_blk(size_t n, int keep) {
    blk_t *b = raw_alloc(sizeof(blk_t) + (n ? n : 1u));
    if (b == NULL) {
        return NULL;
    }
    b->n = n;
    b->keep = (size_t)keep;
    moy_store_lock();
    if (!keep) {
        b->who = moy_store_me();
        b->next = scratch;
        if (scratch != NULL) {
            scratch->prev = b;
        }
        scratch = b;
    }
    mem_now += n;
    if (mem_now > mem_high) {
        mem_high = mem_now;
    }
    moy_store_unlock();
    return b + 1;
}

void *moy_store_alloc(size_t n) {
    return alloc_blk(n, 0);
}

// The kernel's task watchdog (native/moy_kernel), on a board that takes it:
// fed while the frame loop has it armed, at most every half second, so a long
// store call never reads as a hang. Weak, since not every image links it.
#if MOY_ON_BOARD
#include "moy_kernel.h"
#pragma weak moy_kernel_watchdog
#pragma weak moy_kernel_feed
#endif

void moy_store_tick(void) {
    moy_store_used();
    #if MOY_ON_BOARD
    if (!moy_store_on_vm()) {
        return;
    }
    static mp_uint_t last;
    uint32_t t, g, f;
    mp_uint_t now = mp_hal_ticks_ms();
    if (moy_kernel_feed != NULL && moy_kernel_watchdog != NULL && now - last >= 500u
        && moy_kernel_watchdog(&t, &g, &f, false)) {
        last = now;
        moy_kernel_feed();
    }
    #endif
}

void *moy_store_keep(size_t n) {
    return alloc_blk(n, 1);
}

void moy_store_free(void *p, size_t n) {
    (void)n;
    if (p == NULL) {
        return;
    }
    blk_t *b = (blk_t *)p - 1;
    moy_store_lock();
    if (!b->keep) {
        if (b->prev != NULL) {
            b->prev->next = b->next;
        } else {
            scratch = b->next;
        }
        if (b->next != NULL) {
            b->next->prev = b->prev;
        }
    }
    mem_now -= b->n;
    moy_store_unlock();
    raw_free(b);
}

// What a raised call leaves: its open files closed, its working folders left
// and its scratch freed, the calling task's alone.
static void unwind(void) {
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        moy_vol_unwind();
        nlr_pop();
    }
    uintptr_t me = moy_store_me();
    moy_store_lock();
    for (blk_t *b = scratch; b != NULL;) {
        blk_t *next = b->next;
        if (b->who == me) {
            moy_store_free(b + 1, b->n);
        }
        b = next;
    }
    moy_store_unlock();
}

// The same, for a store call made from another module's binding (moy_net's
// webhost, a compiled cart's files) whose own nlr frame caught the raise, at
// the outside of its store calls: every hold the task has is let go.
void moy_store_unwind(void) {
    unwind();
    moy_store_unlock_to(0);
}

// A call from Python holds the store's lock whole; a raise drops what it took.
#define GUARD_BEGIN { nlr_buf_t nlr_; int depth_ = moy_store_lock_depth(); \
    moy_store_lock(); if (nlr_push(&nlr_) == 0) {
#define GUARD_END nlr_pop(); moy_store_unlock(); } else { unwind(); \
    moy_store_unlock_to(depth_); nlr_jump(nlr_.ret_val); } }

// -- the borrow ------------------------------------------------------------------

#if MICROPY_VFS_LFS2
// extmod/vfs_lfs.c's VfsLfs2, which it keeps private: checked on every resolve.
typedef struct {
    mp_obj_base_t base;
    mp_vfs_blockdev_t blockdev;
    bool enable_mtime;
    vstr_t cur_dir;
    struct lfs2_config config;
    lfs2_t lfs;
} lfs2_vfs_t;
extern const mp_obj_type_t mp_type_vfs_lfs2;
#endif

// The kernel's internal volume (moy_kvfs.c), where the image has one.
#include "moy_vol.h"
#pragma weak moy_kvfs_lfs
#pragma weak moy_kvol_state
#pragma weak moy_kvol_ready

// The card's FATFS while it is mounted over its native driver, or NULL
// (moy_card.c); a task other than the VM's never reaches any other FAT.
void *moy_store_card_native(void);

// The VM's task: a thread of the VM's while its mount table stands. Every
// other task (a program's, a service's, the kernel's frame while no VM runs)
// resolves through the volume table and never enters the VM.
int moy_store_on_vm(void) {
    #if MICROPY_PY_THREAD
    if (mp_thread_get_state() == NULL) {
        return 0;
    }
    #endif
    return MP_STATE_VM(vfs_mount_table) != NULL;
}

// The volume table as the VM's mount table holds it (moy_vol.h, THE VOLUME
// TABLE): a KVfs, the card's VfsFat over its native driver, VfsPosix at "/".
// Rebuilt when the mount table changed since the last look, which every
// resolve on the VM's task takes, and at the console's ask after a mount
// (vol_sync).
static uintptr_t s_mounts_seen;

static void table_sync(int force) {
    uintptr_t sig = 0;
    for (mp_vfs_mount_t *m = MP_STATE_VM(vfs_mount_table); m != NULL; m = m->next) {
        sig = sig * 31u + (uintptr_t)m + (uintptr_t)m->obj * 7u + m->len;
    }
    if (!force && sig == s_mounts_seen) {
        return;
    }
    moy_store_lock();
    s_mounts_seen = sig;
    moy_vol_table_clear();
    for (mp_vfs_mount_t *m = MP_STATE_VM(vfs_mount_table); m != NULL; m = m->next) {
        if (m->len == 0 || m->len >= MOY_VOL_TABLE_AT) {
            continue;
        }
        char at[MOY_VOL_TABLE_AT];
        memcpy(at, m->str, m->len);
        at[m->len] = 0;
        #if MICROPY_VFS_LFS2
        if (moy_kvfs_lfs != NULL) {
            void *k = moy_kvfs_lfs(m->obj);
            if (k != NULL) {
                moy_vol_table_set(at, MOY_VOL_KIND_LFS2, k);
                continue;
            }
        }
        #endif
        const mp_obj_type_t *t = mp_obj_get_type(m->obj);
        #if MICROPY_VFS_FAT
        if (t == &mp_fat_vfs_type) {
            void *fs = &((fs_user_mount_t *)MP_OBJ_TO_PTR(m->obj))->fatfs;
            if (fs == moy_store_card_native()) {
                moy_vol_table_set(at, MOY_VOL_KIND_FAT, fs);
                continue;
            }
        }
        #endif
        #if MICROPY_VFS_POSIX
        if (t == &mp_type_vfs_posix && m->len == 1) {
            moy_vol_table_set(at, MOY_VOL_KIND_POSIX, NULL);
            continue;
        }
        #endif
        (void)t;
        moy_vol_table_set(at, MOY_VOL_KIND_VM, NULL);   // the VM's alone
    }
    moy_store_unlock();
}

int moy_vol_at(const char *path, moy_vol_t *v, const char **rest) {
    if (!moy_store_on_vm()) {
        return moy_vol_table_at(path, v, rest);
    }
    table_sync(0);
    const char *r = path;
    mp_vfs_mount_t *m = mp_vfs_lookup_path(path, &r);
    if (m == MP_VFS_ROOT) {
        // the root itself: the volume mounted at "/", where one is
        for (mp_vfs_mount_t *x = MP_STATE_VM(vfs_mount_table); x != NULL; x = x->next) {
            if (x->len == 1) {
                m = x;
                r = "/";
                break;
            }
        }
    }
    if (m == MP_VFS_NONE || m == MP_VFS_ROOT) {
        return MP_ENODEV;
    }
    #if MICROPY_VFS_LFS2
    if (moy_kvfs_lfs != NULL) {
        void *k = moy_kvfs_lfs(m->obj);
        if (k != NULL) {
            v->kind = MOY_VOL_KIND_LFS2;
            v->fs = k;
            *rest = r;
            return 0;
        }
    }
    #endif
    const mp_obj_type_t *t = mp_obj_get_type(m->obj);
    #if MICROPY_VFS_FAT
    if (t == &mp_fat_vfs_type) {
        v->kind = MOY_VOL_KIND_FAT;
        v->fs = &((fs_user_mount_t *)MP_OBJ_TO_PTR(m->obj))->fatfs;
        *rest = r;
        return 0;
    }
    #endif
    #if MICROPY_VFS_LFS2
    if (t == &mp_type_vfs_lfs2) {
        lfs2_vfs_t *o = MP_OBJ_TO_PTR(m->obj);
        if (o->lfs.cfg != &o->config) {
            mp_raise_msg(&mp_type_RuntimeError,
                         MP_ERROR_TEXT("moy_store: VfsLfs2's layout changed"));
        }
        v->kind = MOY_VOL_KIND_LFS2;
        v->fs = &o->lfs;
        *rest = r;
        return 0;
    }
    #endif
    #if MICROPY_VFS_POSIX
    if (t == &mp_type_vfs_posix && m->len == 1) {
        v->kind = MOY_VOL_KIND_POSIX;
        v->fs = NULL;
        *rest = path;
        return 0;
    }
    #endif
    (void)t;
    return MP_ENODEV;
}

int moy_vol_mounts(int (*fn)(void *arg, const char *name), void *arg) {
    if (!moy_store_on_vm()) {
        return moy_vol_table_mounts(fn, arg);
    }
    for (mp_vfs_mount_t *m = MP_STATE_VM(vfs_mount_table); m != NULL; m = m->next) {
        char name[32];
        size_t n = 0;
        while (n + 1 < m->len && n < sizeof name - 1 && m->str[n + 1] != '/') {
            name[n] = m->str[n + 1];
            n++;
        }
        name[n] = 0;
        int r = n > 0 ? fn(arg, name) : 0;
        if (r != 0) {
            return r;
        }
    }
    return 0;
}

// -- arguments and results ----------------------------------------------------------

// The path as an absolute one: a relative path joins the VFS's working folder.
static const char *path_arg(mp_obj_t p) {
    const char *s = mp_obj_str_get_str(p);
    if (s[0] == '/') {
        return s;
    }
    size_t cn;
    const char *cwd = mp_obj_str_get_data(mp_vfs_getcwd(), &cn);
    size_t sn = strlen(s);
    char *out = m_new(char, cn + sn + 2u);
    memcpy(out, cwd, cn);
    size_t k = cn;
    if (k == 0 || out[k - 1u] != '/') {
        out[k++] = '/';
    }
    memcpy(out + k, s, sn + 1u);
    return out;
}

static MP_NORETURN void raise_rc(int rc) {
    if (rc == MP_ENOMEM) {
        mp_raise_type(&mp_type_MemoryError);
    }
    mp_raise_OSError(rc);
}

// A buffer as a str (`text`) or bytes, and freed.
static mp_obj_t take(moy_buf_t *b, int text) {
    mp_obj_t o;
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        o = text ? mp_obj_new_str(b->p, b->n) : mp_obj_new_bytes((const byte *)b->p, b->n);
        nlr_pop();
    } else {
        moy_buf_free(b);
        nlr_jump(nlr.ret_val);
    }
    moy_buf_free(b);
    return o;
}

// -- the module -------------------------------------------------------------------------

static mp_obj_t mod_set_publish_root(mp_obj_t root) {
    int rc = 0;
    const char *r = mp_obj_str_get_str(root);
    GUARD_BEGIN
    rc = moy_fs_root(r);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_set_publish_root_obj, mod_set_publish_root);

static mp_obj_t mod_publish(mp_obj_t path, mp_obj_t data) {
    const char *p = path_arg(path);
    mp_buffer_info_t bi;
    mp_get_buffer_raise(data, &bi, MP_BUFFER_READ);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_fs_publish(p, bi.buf, bi.len);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_publish_obj, mod_publish);

// publish_bak(path, data) then publish_mark(path, data): publish's save in
// two store ops (moy_fs.h).
static mp_obj_t publish_half(mp_obj_t path, mp_obj_t data,
                             int (*half)(const char *, const char *, size_t)) {
    const char *p = path_arg(path);
    mp_buffer_info_t bi;
    mp_get_buffer_raise(data, &bi, MP_BUFFER_READ);
    int rc = 0;
    GUARD_BEGIN
    rc = half(p, bi.buf, bi.len);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}

static mp_obj_t mod_publish_bak(mp_obj_t path, mp_obj_t data) {
    return publish_half(path, data, moy_fs_publish_bak);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_publish_bak_obj, mod_publish_bak);

static mp_obj_t mod_publish_mark(mp_obj_t path, mp_obj_t data) {
    return publish_half(path, data, moy_fs_publish_mark);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_publish_mark_obj, mod_publish_mark);

static mp_obj_t mod_write(mp_obj_t path, mp_obj_t data) {
    const char *p = path_arg(path);
    mp_buffer_info_t bi;
    mp_get_buffer_raise(data, &bi, MP_BUFFER_READ);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_fs_write(p, bi.buf, bi.len);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_write_obj, mod_write);

static mp_obj_t mod_write_bytes(mp_obj_t path, mp_obj_t data) {
    const char *p = path_arg(path);
    mp_buffer_info_t bi;
    mp_get_buffer_raise(data, &bi, MP_BUFFER_READ);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_fs_write_bytes(p, bi.buf, bi.len);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_write_bytes_obj, mod_write_bytes);

static mp_obj_t mod_read_recover(size_t n_args, const mp_obj_t *args) {
    const char *p = path_arg(args[0]);
    const char *at = NULL;
    if (n_args > 1 && args[1] != mp_const_none) {
        at = mp_obj_str_get_str(args[1]);
    }
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    if (at != NULL) {
        // A name relative to the working folder opens more cheaply only where
        // the volume keeps that folder itself: FAT, the same FATFS.
        moy_vol_t a, w;
        const char *ra, *rw;
        if (moy_vol_at(p, &a, &ra) != 0 || moy_vol_at(at, &w, &rw) != 0
            || a.kind != MOY_VOL_KIND_FAT || w.kind != a.kind || w.fs != a.fs) {
            at = NULL;
        }
    }
    rc = moy_fs_read(p, at, &b);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return take(&b, 1);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_read_recover_obj, 1, 2, mod_read_recover);

// read_strict(path): read_recover for a caller that writes the text back.
static mp_obj_t mod_read_strict(mp_obj_t path) {
    const char *p = path_arg(path);
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    rc = moy_fs_read_strict(p, &b);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return take(&b, 1);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_read_strict_obj, mod_read_strict);

static mp_obj_t mod_read(mp_obj_t path) {
    const char *p = path_arg(path);
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    rc = moy_fs_read_file(p, (size_t)-1, &b);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return take(&b, 1);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_read_obj, mod_read);

static mp_obj_t mod_read_bytes(mp_obj_t path, mp_obj_t cap) {
    const char *p = path_arg(path);
    mp_int_t c = mp_obj_get_int(cap);
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    rc = moy_fs_read_file(p, c < 0 ? 0 : (size_t)c, &b);
    GUARD_END
    if (rc == MOY_EFBIG) {
        return mp_const_none;
    }
    if (rc) {
        raise_rc(rc);
    }
    return take(&b, 0);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_read_bytes_obj, mod_read_bytes);

static mp_obj_t mod_read_stamped(mp_obj_t path) {
    const char *p = path_arg(path);
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    rc = moy_fs_read_stamped(p, &b);
    GUARD_END
    if (rc == MOY_FS_NONE) {
        return mp_const_none;
    }
    if (rc) {
        raise_rc(rc);
    }
    return take(&b, 1);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_read_stamped_obj, mod_read_stamped);

static mp_obj_t stamp_tuple(uint32_t chars, uint32_t crc) {
    mp_obj_t t[2] = { mp_obj_new_int_from_uint(chars), mp_obj_new_int_from_uint(crc) };
    return mp_obj_new_tuple(2, t);
}

static mp_obj_t mod_bak_stamp(mp_obj_t path) {
    const char *p = path_arg(path);
    uint32_t chars = 0, crc = 0;
    int ok = 0;
    GUARD_BEGIN
    ok = moy_fs_bak_stamp(p, &chars, &crc);
    GUARD_END
    return ok ? stamp_tuple(chars, crc) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_bak_stamp_obj, mod_bak_stamp);

static mp_obj_t mod_bak_path(mp_obj_t path) {
    const char *p = mp_obj_str_get_str(path);       // a name stays a name
    size_t n = moy_fs_bak_into(p, NULL, 0);
    vstr_t v;
    vstr_init_len(&v, n - 1u);
    moy_fs_bak_into(p, v.buf, n);
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_bak_path_obj, mod_bak_path);

// crc_file(path, crc): (length, crc32) of the file at `path`, its crc
// continuing `crc` (binascii.crc32's chaining), or None when it does not read.
static mp_obj_t mod_crc_file(mp_obj_t path, mp_obj_t seed) {
    const char *p = path_arg(path);
    uint32_t crc = (uint32_t)mp_obj_get_int_truncated(seed), n = 0;
    int rc = -1;
    GUARD_BEGIN
    rc = moy_fs_crc32_file(p, &crc, &n);
    GUARD_END
    return rc == 0 ? stamp_tuple(n, crc) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_crc_file_obj, mod_crc_file);

static mp_obj_t mod_stamp(mp_obj_t data) {
    mp_buffer_info_t bi;
    mp_get_buffer_raise(data, &bi, MP_BUFFER_READ);
    uint32_t chars, crc;
    moy_fs_stamp(bi.buf, bi.len, &chars, &crc);
    return stamp_tuple(chars, crc);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_stamp_obj, mod_stamp);

static mp_obj_t mod_claim(mp_obj_t path, mp_obj_t dest, mp_obj_t stamp) {
    const char *p = path_arg(path), *d = path_arg(dest);
    mp_obj_t *st;
    mp_obj_get_array_fixed_n(stamp, 2, &st);
    uint32_t chars = (uint32_t)mp_obj_get_int_truncated(st[0]);
    uint32_t crc = (uint32_t)mp_obj_get_int_truncated(st[1]);
    int ok = 0;
    GUARD_BEGIN
    ok = moy_fs_claim(p, d, chars, crc);
    GUARD_END
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_claim_obj, mod_claim);

static mp_obj_t mod_forget_bak(mp_obj_t path) {
    const char *p = path_arg(path);
    GUARD_BEGIN
    moy_fs_forget_bak(p);
    GUARD_END
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_forget_bak_obj, mod_forget_bak);

// heal(path): the backup's text written over `path`, best effort (moy_fs_heal).
static mp_obj_t mod_heal(mp_obj_t path) {
    const char *p = path_arg(path);
    GUARD_BEGIN
    moy_fs_heal(p);
    GUARD_END
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_heal_obj, mod_heal);

static mp_obj_t mod_unmark(mp_obj_t path) {
    moy_fs_unmark(path_arg(path));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_unmark_obj, mod_unmark);

// _remove and _mkdir: an error is the caller's to ignore.
static mp_obj_t mod_remove(mp_obj_t path) {
    const char *p = path_arg(path);
    GUARD_BEGIN
    moy_fs_remove(p);
    GUARD_END
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_remove_obj, mod_remove);

// replace(tmp, path): a file staged whole put in its place (moy_fs_replace).
static mp_obj_t mod_replace(mp_obj_t tmp, mp_obj_t path) {
    const char *t = path_arg(tmp), *p = path_arg(path);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_fs_replace(t, p);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_replace_obj, mod_replace);

static mp_obj_t mod_let_go(void) {
    GUARD_BEGIN
    moy_fs_let_go();
    GUARD_END
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_let_go_obj, mod_let_go);

static mp_obj_t mod_mkdir(mp_obj_t path) {
    const char *p = path_arg(path);
    GUARD_BEGIN
    moy_fs_mkdir(p);
    GUARD_END
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_mkdir_obj, mod_mkdir);

static mp_obj_t mod_exists(mp_obj_t path) {
    const char *p = path_arg(path);
    int ok = 0;
    GUARD_BEGIN
    ok = moy_fs_exists(p);
    GUARD_END
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_exists_obj, mod_exists);

// -- JSON as Python objects -------------------------------------------------------------
//
// What json.loads makes of a scanned span: a dict (a repeated key keeps its
// last value), a list, a str, an int (any size), a float, True, False, None.

static mp_obj_t json_str(const char *v, const char *ve) {
    size_t n = moy_json_strlen(v, ve);
    vstr_t vs;
    vstr_init_len(&vs, n);
    moy_json_str(v, ve, vs.buf);
    return mp_obj_new_str_from_vstr(&vs);
}

// `depth` containers deep (the outermost is the first): past MOY_JSON_DEPTH,
// or with the C stack short, it raises instead of recursing.
static mp_obj_t json_obj(const char *v, const char *ve, uint32_t depth) {
    switch (moy_json_kind(v, ve)) {
        case MOY_JSON_STR:
            return json_str(v, ve);
        case MOY_JSON_INT:
            return mp_parse_num_integer(v, (size_t)(ve - v), 10, NULL);
        case MOY_JSON_FLOAT:
            #if MICROPY_PY_BUILTINS_FLOAT
            if (*v == 'N') {
                return mp_obj_new_float(MICROPY_FLOAT_C_FUN(nan)(""));
            }
            if (*v == 'I' || (*v == '-' && v[1] == 'I')) {
                mp_float_t inf = (mp_float_t)INFINITY;
                return mp_obj_new_float(*v == '-' ? -inf : inf);
            }
            return mp_parse_num_float(v, (size_t)(ve - v), false, NULL);
            #else
            return mp_const_none;
            #endif
        case MOY_JSON_ARR: {
            if (depth > MOY_JSON_DEPTH) {
                mp_raise_ValueError(MP_ERROR_TEXT("JSON nested too deep"));
            }
            MP_STACK_CHECK();
            mp_obj_t l = mp_obj_new_list(0, NULL);
            moy_json_iter_t it;
            const char *e, *ee;
            moy_json_iter(&it, v, ve);
            while (moy_json_next(&it, NULL, NULL, &e, &ee)) {
                mp_obj_list_append(l, json_obj(e, ee, depth + 1u));
            }
            return l;
        }
        case MOY_JSON_OBJ: {
            if (depth > MOY_JSON_DEPTH) {
                mp_raise_ValueError(MP_ERROR_TEXT("JSON nested too deep"));
            }
            MP_STACK_CHECK();
            mp_obj_t d = mp_obj_new_dict(0);
            moy_json_iter_t it;
            const char *k, *ke, *e, *ee;
            moy_json_iter(&it, v, ve);
            while (moy_json_next(&it, &k, &ke, &e, &ee)) {
                mp_obj_dict_store(d, json_str(k, ke), json_obj(e, ee, depth + 1u));
            }
            return d;
        }
        case MOY_JSON_TRUE:
            return mp_const_true;
        case MOY_JSON_FALSE:
            return mp_const_false;
        default:
            return mp_const_none;
    }
}

static mp_obj_t json_or(moy_cat_json_t f, mp_obj_t dflt) {
    return f.v != NULL ? json_obj(f.v, f.e, 1u) : dflt;
}

static mp_obj_t int_or(const moy_cat_int_t *i, mp_obj_t dflt) {
    if (i->kind == 1) {
        return mp_obj_new_int_from_ll(i->value);
    }
    if (i->kind == 2) {
        const char *v = i->json.v, *ve = i->json.e;
        if (moy_json_kind(v, ve) == MOY_JSON_INT) {
            return mp_parse_num_integer(v, (size_t)(ve - v), 10, NULL);
        }
        #if MICROPY_PY_BUILTINS_FLOAT
        if (moy_json_kind(v, ve) == MOY_JSON_FLOAT) {
            return mp_obj_new_int_from_float(mp_obj_get_float(json_obj(v, ve, 1u)));
        }
        #endif
        mp_obj_t s = json_obj(v, ve, 1u);
        return mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_int), s);
    }
    return dflt;
}

static mp_obj_t new_str(const char *p, size_t n) {
    return mp_obj_new_str(p, n);
}

static void put(mp_obj_t d, qstr k, mp_obj_t v) {
    mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(k), v);
}

typedef struct {
    mp_obj_t out;               // the list, or the one entry
    const char *root;           // the path's prefix, or the whole path
    size_t root_n;
    int whole_path;
    int lean;                   // load: the sprites' text left out
    mp_obj_t path;              // load: the path, which each pack reference names
    mp_obj_t into;              // load: the dict it fills, or MP_OBJ_NULL for a new one
} cat_ctx_t;

static void cat_note(void *ctx, const char *what, const char *path,
                     const char *detail) {
    (void)ctx;
    if (detail != NULL) {
        mp_printf(&mp_plat_print, "Moybyte cart %s: %s %s\n", what, path, detail);
    } else {
        mp_printf(&mp_plat_print, "Moybyte cart %s: %s\n", what, path);
    }
}

static mp_obj_t held(mp_obj_t d, qstr k) {
    mp_map_elem_t *el = mp_map_lookup(mp_obj_dict_get_map(d), MP_OBJ_NEW_QSTR(k), MP_MAP_LOOKUP);
    return el != NULL ? el->value : MP_OBJ_NULL;
}

static int is_text(mp_obj_t v, const char *p, size_t n) {
    size_t vn = 0;
    const char *t = v != MP_OBJ_NULL && mp_obj_is_str(v) ? mp_obj_str_get_data(v, &vn) : NULL;
    return t != NULL && vn == n && memcmp(t, p, n) == 0;
}

// The manifest's text `f` as field `k`, the object `d` has where it says the same.
static void put_text(mp_obj_t d, qstr k, moy_cat_json_t f, qstr dflt) {
    char t[64];
    if (f.v != NULL && *f.v == '"' && moy_json_strlen(f.v, f.e) <= sizeof t
        && is_text(held(d, k), t, moy_json_str(f.v, f.e, t))) {
        return;
    }
    put(d, k, json_or(f, MP_OBJ_NEW_QSTR(dflt)));
}

// What the Editor writes of a cart's manifest: its name, its author and its
// levels. A launch reads an entry again that nobody wrote since, and keeps what
// it holds.
static void put_made(mp_obj_t d, const moy_cat_entry_t *e) {
    put_text(d, MP_QSTR_title, e->title, MP_QSTR_cart);
    put_text(d, MP_QSTR_author, e->author, MP_QSTR_);
    mp_obj_t was = held(d, MP_QSTR_scene_names);
    if (was != MP_OBJ_NULL && mp_obj_is_type(was, &mp_type_list)) {
        size_t n, i = 0;
        mp_obj_t *v;
        mp_obj_list_get(was, &n, &v);
        while (n == e->scenes_n && i < n && is_text(v[i], e->scenes[i], e->scene_n[i])) {
            i++;
        }
        if (n == e->scenes_n && i == n) {
            return;
        }
    }
    mp_obj_t sn = mp_obj_new_list(0, NULL);
    for (size_t i = 0; i < e->scenes_n; i++) {
        mp_obj_list_append(sn, new_str(e->scenes[i], e->scene_n[i]));
    }
    put(d, MP_QSTR_scene_names, sn);
}

// What the Blocks write with a cart's code (moy_carts.follow_blocks).
static void put_run(mp_obj_t d, const moy_cat_entry_t *e) {
    put(d, MP_QSTR_fps, json_or(e->fps, MP_OBJ_NEW_SMALL_INT(e->spec ? 30 : 0)));
    put(d, MP_QSTR_extensions, json_or(e->extensions, mp_obj_new_list(0, NULL)));
    if (e->input_n == MOY_CAT_NO_INPUT) {
        put(d, MP_QSTR_input, mp_const_none);
    } else {
        static const qstr kinds[MOY_CAT_INPUT_KINDS] = {
            MP_QSTR_buttons, MP_QSTR_touch, MP_QSTR_keyboard,
        };
        mp_obj_t t = mp_obj_new_tuple(e->input_n, NULL);
        for (size_t i = 0; i < e->input_n; i++) {
            ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(t))->items[i] = MP_OBJ_NEW_QSTR(kinds[e->input[i]]);
        }
        put(d, MP_QSTR_input, t);
    }
}

static mp_obj_t entry_dict(const cat_ctx_t *c, const moy_cat_entry_t *e) {
    mp_obj_t d = mp_obj_new_dict(28);
    if (c->whole_path) {
        put(d, MP_QSTR_path, new_str(c->root, c->root_n));
    } else {
        vstr_t vs;
        vstr_init(&vs, c->root_n + e->folder_n + 1u);
        vstr_add_strn(&vs, c->root, c->root_n);
        vstr_add_byte(&vs, '/');
        vstr_add_strn(&vs, e->folder, e->folder_n);
        put(d, MP_QSTR_path, mp_obj_new_str_from_vstr(&vs));
    }
    put(d, MP_QSTR_id, new_str(e->id, e->id_n));
    put_made(d, e);
    put(d, MP_QSTR_type, json_or(e->type, MP_OBJ_NEW_QSTR(e->spec ? MP_QSTR_game : MP_QSTR_app)));
    put(d, MP_QSTR_runtime, json_or(e->runtime,
                                    MP_OBJ_NEW_QSTR(e->spec ? MP_QSTR_lua : MP_QSTR_python)));
    put(d, MP_QSTR_main, new_str(e->main, e->main_n));
    put(d, MP_QSTR_memory, e->compiled ? int_or(&e->memory, mp_const_none) : mp_const_none);
    put(d, MP_QSTR_writable, e->writable_ok ? json_or(e->writable, mp_const_none)
                                                          : mp_const_none);
    put(d, MP_QSTR_audio_ring, int_or(&e->audio_ring, mp_const_none));
    put(d, MP_QSTR_api, int_or(&e->api, mp_const_none));
    put(d, MP_QSTR_needs, json_or(e->needs, mp_const_none));
    put(d, MP_QSTR_version, int_or(&e->version, MP_OBJ_NEW_SMALL_INT(0)));
    put(d, MP_QSTR_format, json_or(e->format, mp_obj_new_str(MOY_CAT_FORMAT,
                                                             strlen(MOY_CAT_FORMAT))));
    put(d, MP_QSTR_graduated, mp_obj_new_bool(e->graduated));
    put(d, MP_QSTR_glass, mp_obj_new_bool(e->glass));
    put(d, MP_QSTR_wasi, mp_obj_new_bool(e->wasi));
    put(d, MP_QSTR_pictures, json_or(e->pictures, mp_const_none));
    put(d, MP_QSTR_min_screen, json_or(e->screen, mp_const_none));
    put(d, MP_QSTR_saver, json_or(e->saver, mp_const_none));
    put(d, MP_QSTR_native, json_or(e->native, mp_const_none));
    put_run(d, e);
    put(d, MP_QSTR_palette, json_or(e->palette, mp_const_none));
    if (e->icon_ok) {
        mp_obj_t t[3] = { mp_obj_new_int_from_ll(e->icon[0]),
                          mp_obj_new_int_from_ll(e->icon[1]),
                          mp_obj_new_int_from_ll(e->icon[2]) };
        put(d, MP_QSTR_icon, mp_obj_new_tuple(3, t));
    } else {
        put(d, MP_QSTR_icon, mp_const_none);
    }
    put(d, MP_QSTR_edit, json_or(e->edit, mp_obj_new_list(0, NULL)));
    put(d, MP_QSTR_permissions, json_or(e->permissions, mp_obj_new_list(0, NULL)));
    put(d, MP_QSTR_required, json_or(e->required, mp_obj_new_list(0, NULL)));
    put(d, MP_QSTR_handles, json_or(e->handles, mp_obj_new_list(0, NULL)));
    put(d, MP_QSTR_receives, json_or(e->receives, mp_const_none));
    put(d, MP_QSTR_entries, json_or(e->entries, mp_const_none));
    put(d, MP_QSTR_achievements, json_or(e->achievements, mp_const_none));
    put(d, MP_QSTR_buttons, MP_OBJ_NEW_SMALL_INT(e->buttons));
    if (e->canvas == 1) {
        mp_obj_t t[2] = { MP_OBJ_NEW_SMALL_INT(e->canvas_w), MP_OBJ_NEW_SMALL_INT(e->canvas_h) };
        put(d, MP_QSTR_canvas, mp_obj_new_tuple(2, t));
    } else {
        put(d, MP_QSTR_canvas, e->canvas == 2 ? json_or(e->canvas_raw, mp_const_none)
                                              : mp_const_none);
    }
    put(d, MP_QSTR_description, e->desc != NULL ? new_str(e->desc, e->desc_n) : mp_const_none);
    put(d, MP_QSTR_genre, e->genre != NULL ? new_str(e->genre, strlen(e->genre)) : mp_const_none);
    mp_obj_t tg = mp_obj_new_list(0, NULL);
    for (size_t i = 0; i < e->tags_n; i++) {
        mp_obj_list_append(tg, new_str(e->tags[i], strlen(e->tags[i])));
    }
    put(d, MP_QSTR_tags, tg);
    if (e->animates) {
        put(d, MP_QSTR_animates, mp_const_true);
    }
    if (e->front) {
        put(d, MP_QSTR_start_page, mp_const_true);
    }
    if (e->read_only) {
        put(d, MP_QSTR_read_only, mp_const_true);
    }
    if (e->broken != NULL) {
        put(d, MP_QSTR_broken, mp_obj_new_str(e->broken, strlen(e->broken)));
    }
    if (e->rows) {
        mp_obj_t want = mp_obj_new_list(e->ph, NULL);
        for (size_t i = 0; i < e->ph; i++) {
            ((mp_obj_list_t *)MP_OBJ_TO_PTR(want))->items[i] =
                e->want[i] != NULL ? new_str(e->want[i], e->want_n[i]) : mp_const_none;
        }
        mp_obj_t t[3] = { MP_OBJ_NEW_SMALL_INT(e->pw), MP_OBJ_NEW_SMALL_INT(e->ph), want };
        put(d, MP_QSTR_icon_rows, mp_obj_new_tuple(3, t));
    } else {
        put(d, MP_QSTR_icon_rows, mp_const_none);
    }
    return d;
}

static int cat_list(void *ctx, const moy_cat_entry_t *e) {
    cat_ctx_t *c = ctx;
    mp_obj_list_append(c->out, entry_dict(c, e));
    return 0;
}

static int cat_one(void *ctx, const moy_cat_entry_t *e) {
    cat_ctx_t *c = ctx;
    c->out = entry_dict(c, e);
    return 0;
}

// catalogue(root): every cart folder's entry, in folder order; None when the
// root will not list.
static mp_obj_t mod_catalogue(mp_obj_t root) {
    cat_ctx_t c;
    c.root = mp_obj_str_get_data(root, &c.root_n);
    c.whole_path = 0;
    c.out = mp_obj_new_list(0, NULL);
    const char *p = path_arg(root);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_cat_scan(p, cat_list, cat_note, &c);
    GUARD_END
    if (rc == MOY_FS_NONE) {
        return mp_const_none;
    }
    if (rc) {
        raise_rc(rc);
    }
    return c.out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_catalogue_obj, mod_catalogue);

// entry(path): the folder's entry, or None when it is no cart.
static mp_obj_t mod_entry(mp_obj_t path) {
    cat_ctx_t c;
    c.root = mp_obj_str_get_data(path, &c.root_n);
    c.whole_path = 1;
    c.out = mp_const_none;
    const char *p = path_arg(path);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_cat_entry(p, cat_one, cat_note, &c);
    GUARD_END
    if (rc && rc != MOY_FS_NONE) {
        raise_rc(rc);
    }
    return c.out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_entry_obj, mod_entry);

// -- loading a cart ---------------------------------------------------------------------

// A text as a str, once more after a collect if the heap said no: the main
// script is the largest single allocation a load makes (moy_carts._read_main).
static mp_obj_t big_str(const char *p, size_t n) {
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_obj_t o = mp_obj_new_str(p, n);
        nlr_pop();
        return o;
    }
    if (!mp_obj_is_subclass_fast(MP_OBJ_FROM_PTR(((mp_obj_base_t *)nlr.ret_val)->type),
                                 MP_OBJ_FROM_PTR(&mp_type_MemoryError))) {
        nlr_jump(nlr.ret_val);
    }
    gc_collect();
    return mp_obj_new_str(p, n);
}

static mp_obj_t text_or_none(const char *p, size_t n) {
    return p != NULL ? mp_obj_new_str(p, n) : mp_const_none;
}

static mp_obj_t files_list(const moy_load_file_t *f, size_t n) {
    mp_obj_t l = mp_obj_new_list(0, NULL);
    for (size_t i = 0; i < n; i++) {
        mp_obj_t t[2] = { mp_obj_new_str(f[i].name, f[i].name_n),
                          f[i].text != NULL ? mp_obj_new_str(f[i].text, f[i].n) : mp_const_none };
        mp_obj_list_append(l, mp_obj_new_tuple(2, t));
    }
    return l;
}

static mp_obj_t files_dict(const moy_load_file_t *f, size_t n) {
    mp_obj_t d = mp_obj_new_dict(n);
    for (size_t i = 0; i < n; i++) {
        mp_obj_dict_store(d, mp_obj_new_str(f[i].name, f[i].name_n),
                          mp_obj_new_str(f[i].text, f[i].n));
    }
    return d;
}

// dict.update(x) for what moy_cat's dict_takes let through: a mapping or pairs.
static void update_from(mp_obj_t d, const char *v, const char *ve) {
    if (v == NULL) {
        return;
    }
    moy_json_iter_t it, pair;
    const char *k, *ke, *x, *xe, *y, *ye;
    if (*v == '{') {
        moy_json_iter(&it, v, ve);
        while (moy_json_next(&it, &k, &ke, &x, &xe)) {
            mp_obj_dict_store(d, json_str(k, ke), json_obj(x, xe, 1u));
        }
    } else if (*v == '[') {
        moy_json_iter(&it, v, ve);
        while (moy_json_next(&it, NULL, NULL, &x, &xe)) {
            moy_json_iter(&pair, x, xe);
            moy_json_next(&pair, NULL, NULL, &k, &ke);
            moy_json_next(&pair, NULL, NULL, &y, &ye);
            mp_obj_dict_store(d, json_obj(k, ke, 1u), json_obj(y, ye, 1u));
        }
    }
}

static int load_one(void *ctx, const moy_cart_t *c) {
    cat_ctx_t *cc = ctx;
    mp_obj_t d = cc->into;
    if (d == MP_OBJ_NULL) {
        d = entry_dict(cc, &c->e);
        mp_obj_dict_delete(d, MP_OBJ_NEW_QSTR(MP_QSTR_icon_rows));
    } else {
        // An entry the shelf holds: its fields are the catalogue's, and of
        // what the shelf drops (CartManager.slim) only the palette is one.
        // Read again is what is written in place behind the entry the shelf
        // holds: `graduated` (the journal's grad commits, a graduation and an
        // undo across one, moy_journal.c), what the Blocks write with a
        // cart's code (moy_carts.follow_blocks) and what the Editor writes
        // of its manifest.
        put(d, MP_QSTR_palette, json_or(c->e.palette, mp_const_none));
        put(d, MP_QSTR_graduated, mp_obj_new_bool(c->e.graduated));
        put_run(d, &c->e);
        put_made(d, &c->e);
    }
    mp_obj_t cfg = mp_obj_new_dict(0);
    update_from(cfg, c->cfg_manifest.p, c->cfg_manifest.e);
    update_from(cfg, c->cfg_file.p, c->cfg_file.e);
    put(d, MP_QSTR_cfg, cfg);
    if (!cc->lean) {
        put(d, MP_QSTR_flags, text_or_none(c->flags, c->flags_n));
    }
    put(d, MP_QSTR_src, c->src != NULL ? big_str(c->src, c->src_n) : mp_const_none);
    put(d, MP_QSTR_mpy, c->mpy != NULL ? mp_obj_new_str(c->mpy, c->mpy_n) : mp_const_none);
    put(d, MP_QSTR_mpy_layout, mp_obj_new_bool(c->mpy_flags & MOY_MPY_LAYOUT));
    put(d, MP_QSTR_mpy_flags, mp_obj_new_int_from_uint(c->mpy_flags));
    put(d, MP_QSTR_src_before, files_list(c->before, c->before_n));
    put(d, MP_QSTR_src_after, files_list(c->after, c->after_n));
    if (!cc->lean) {
        put(d, MP_QSTR_sprites, text_or_none(c->sprites, c->sprites_n));
    }
    if (!cc->lean) {
        put(d, MP_QSTR_sounds, c->sounds.p != NULL ? json_obj(c->sounds.p, c->sounds.e, 1u)
                                                    : mp_const_none);
    }
    if (!cc->lean) {
        put(d, MP_QSTR_map, text_or_none(c->map, c->map_n));
    }
    put(d, MP_QSTR_blocks, c->blocks.p != NULL ? json_obj(c->blocks.p, c->blocks.e, 1u)
                                                : mp_const_none);
    mp_obj_t images = files_dict(c->images, c->images_n);
    for (size_t i = 0; i < c->packed_n; i++) {
        const moy_load_ref_t *p = &c->packed[i];
        mp_obj_t t[3] = { cc->path, mp_obj_new_int_from_uint(p->at),
                          mp_obj_new_int_from_uint(p->n) };
        mp_obj_dict_store(images, mp_obj_new_str(p->name, p->name_n), mp_obj_new_tuple(3, t));
    }
    put(d, MP_QSTR_images, images);
    if (!cc->lean) {
        put(d, MP_QSTR_scenes, files_dict(c->scenes, c->scenes_n));
    }
    cc->out = d;
    return 0;
}

// load(path, lean=False, into=None): the cart whole, or None when it will
// not load; lean, without its sprites', map's, flags' and scenes' texts and
// its sounds (no "sprites", "map", "flags", "scenes" or "sounds" key), which
// their builders read from the folder where it is built (the sounds' the
// kernel's audio, moy_audio.bank_file), and a Lua cart's scripts' texts None,
// which its run reads out of the folder as it parses (moy_load.h). Its
// "images" holds each loose image's text and each image of its pack as a
// reference, (path, offset, length) (moy_load.h's `packed`). `into`, the
// cart's entry as the shelf holds it, is filled with what loading adds to
// an entry (moy_carts.PAYLOADS and the palette) and what is written in place
// behind it read again (load_one), and answered, its entry's other fields
// untouched.
static mp_obj_t mod_load(size_t n_args, const mp_obj_t *args) {
    mp_obj_t path = args[0];
    cat_ctx_t c;
    c.root = mp_obj_str_get_data(path, &c.root_n);
    c.whole_path = 1;
    c.lean = n_args > 1 && mp_obj_is_true(args[1]);
    c.path = path;
    c.into = n_args > 2 && args[2] != mp_const_none ? args[2] : MP_OBJ_NULL;
    if (c.into != MP_OBJ_NULL && !mp_obj_is_type(c.into, &mp_type_dict)) {
        mp_raise_TypeError(MP_ERROR_TEXT("into: a dict"));
    }
    c.out = mp_const_none;
    const char *p = path_arg(path);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_cat_load(p, c.lean, load_one, cat_note, &c);
    GUARD_END
    if (rc && rc != MOY_FS_NONE) {
        raise_rc(rc);
    }
    return c.out;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_load_obj, 1, 3, mod_load);

// -- the journal ---------------------------------------------------------------------------

// files: None (every file) or a sequence of names, as C strings on the gc heap.
static const char *const *file_list(mp_obj_t files, size_t *n) {
    if (files == mp_const_none) {
        *n = 0;
        return NULL;
    }
    mp_obj_t *items;
    mp_obj_get_array(files, n, &items);
    const char **out = m_new(const char *, *n ? *n : 1u);
    for (size_t i = 0; i < *n; i++) {
        out[i] = mp_obj_str_get_str(items[i]);
    }
    return out;
}

// A file's text: a str or a Text (`tree_text`).
static const char *text_arg(mp_obj_t o, size_t *n) {
    mp_buffer_info_t bi;
    mp_get_buffer_raise(o, &bi, MP_BUFFER_READ);
    *n = bi.len;
    return bi.buf;
}

#ifdef MOY_CONSOLE
// journal_base(cart, files, sounds, mark, ts, set, what) -> the newest step the
// files and those of `set` (None: no more) stand at, 0 for none; the last
// `sounds` of the files are recordings; `what`: what each becomes (text, bytes,
// None: removed), or None
static mp_obj_t mod_journal_base(size_t n_args, const mp_obj_t *a) {
    const char *cart = path_arg(a[0]);
    size_t nf;
    const char *const *files = file_list(a[1], &nf);
    size_t sounds = (size_t)mp_obj_get_int(a[2]);
    int mark = mp_obj_is_true(a[3]);
    int64_t t = mp_obj_get_int(a[4]);
    size_t ns;
    const char *const *set = file_list(a[5], &ns);
    moy_jfile_t *what = NULL;
    uint32_t step = 0;
    int rc = 0;
    if (sounds > nf) {
        mp_raise_ValueError(NULL);
    }
    if (a[6] != mp_const_none) {
        mp_obj_t *items;
        mp_obj_get_array_fixed_n(a[6], nf, &items);
        what = m_new0(moy_jfile_t, nf + 1u);
        for (size_t i = 0; i < nf; i++) {
            what[i].file = files[i];
            what[i].data = items[i] == mp_const_none ? NULL : text_arg(items[i], &what[i].n);
        }
    }
    GUARD_BEGIN
    rc = moy_journal_base(cart, files, nf, sounds, set, ns, mark, what, t, &step);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_obj_new_int_from_uint(step);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_journal_base_obj, 7, 7, mod_journal_base);

static mp_obj_t mod_journal_follow(mp_obj_t cart_o, mp_obj_t files_o, mp_obj_t ts_o) {
    const char *cart = path_arg(cart_o);
    size_t nf;
    const char *const *files = file_list(files_o, &nf);
    int64_t t = mp_obj_get_int(ts_o);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_journal_follow(cart, files, nf, t);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_journal_follow_obj, mod_journal_follow);

static mp_obj_t mod_journal_gen(void) {
    return mp_obj_new_int_from_uint(moy_journal_gen());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_journal_gen_obj, mod_journal_gen);

static mp_obj_t mod_journal_done(mp_obj_t cart_o) {
    const char *cart = path_arg(cart_o);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_journal_done(cart);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_journal_done_obj, mod_journal_done);
#endif

// A step as Python gives it: ts, step (0 opens one), at (None: where the file
// stands), set (None or names), note (None or JSON text), exact.
static moy_jstep_t step_args(const mp_obj_t *a) {
    moy_jstep_t st = { .ts = mp_obj_get_int(a[0]), .step = (uint32_t)mp_obj_get_int(a[1]),
                       .at = a[2] == mp_const_none ? -1 : mp_obj_get_int(a[2]) };
    st.set = file_list(a[3], &st.nset);
    if (a[4] != mp_const_none) {
        st.note = mp_obj_str_get_data(a[4], &st.note_n);
    }
    st.exact = mp_obj_is_true(a[5]);
    return st;
}

#ifdef MOY_CONSOLE
// journal_append(cart, file, data | None, grad, ts, step, at, set, note, exact)
// -> seq | None
static mp_obj_t mod_journal_append(size_t n_args, const mp_obj_t *args) {
    const char *cart = path_arg(args[0]);
    const char *file = mp_obj_str_get_str(args[1]);
    size_t dn = 0;
    const char *data = args[2] == mp_const_none ? NULL : text_arg(args[2], &dn);
    int grad = args[3] == mp_const_none ? -1 : (mp_obj_get_int(args[3]) != 0);
    moy_jstep_t st = step_args(args + 4);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_journal_append(cart, file, data, dn, grad, &st);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return st.seq ? mp_obj_new_int_from_uint(st.seq) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_journal_append_obj, 10, 10, mod_journal_append);

// journal_sound(cart, file, pcm | None, ts, step, at, set, note, exact) -> seq | None
static mp_obj_t mod_journal_sound(size_t n_args, const mp_obj_t *args) {
    const char *cart = path_arg(args[0]);
    const char *file = mp_obj_str_get_str(args[1]);
    mp_buffer_info_t b = { 0 };
    if (args[2] != mp_const_none) {
        mp_get_buffer_raise(args[2], &b, MP_BUFFER_READ);
    }
    moy_jstep_t st = step_args(args + 3);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_journal_sound(cart, file, b.buf, b.len, &st);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return st.seq ? mp_obj_new_int_from_uint(st.seq) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_journal_sound_obj, 9, 9, mod_journal_sound);

// What a walk or a recovery moved, as its JSON text, or None.
static mp_obj_t walk(mp_obj_t cart_o, mp_obj_t files_o, int how, int64_t at) {
    const char *cart = path_arg(cart_o);
    size_t nf;
    const char *const *files = file_list(files_o, &nf);
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    rc = how < 0 ? moy_journal_recover(cart, &b)
         : moy_journal_walk(cart, how, files, nf, at, &b);
    GUARD_END
    if (rc < 0) {
        raise_rc(-rc);
    }
    return rc ? take(&b, 1) : mp_const_none;
}

static mp_obj_t mod_journal_recover(mp_obj_t cart) {
    return walk(cart, mp_const_none, -1, -1);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_journal_recover_obj, mod_journal_recover);

// journal_walk(cart, how, files | None, at | None): how is MOY_JOURNAL_*.
static mp_obj_t mod_journal_walk(size_t n_args, const mp_obj_t *a) {
    int how = mp_obj_get_int(a[1]);
    if (how < MOY_JOURNAL_UNDO || how > MOY_JOURNAL_GO) {
        mp_raise_ValueError(NULL);
    }
    return walk(a[0], a[2], how, a[3] == mp_const_none ? -1 : mp_obj_get_int(a[3]));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_journal_walk_obj, 4, 4, mod_journal_walk);

static void look_text(void *ctx, const char *file, const char *text, size_t n) {
    mp_obj_dict_store(*(mp_obj_t *)ctx, mp_obj_new_str(file, strlen(file)),
                      text == NULL ? mp_const_none : mp_obj_new_str(text, n));
}

// journal_look(cart, redo, files | None, at | None): None, or what walk says of
// the step and {file: its text}.
static mp_obj_t mod_journal_look(size_t n_args, const mp_obj_t *a) {
    const char *cart = path_arg(a[0]);
    int redo = mp_obj_is_true(a[1]);
    size_t nf;
    const char *const *files = file_list(a[2], &nf);
    int64_t at = a[3] == mp_const_none ? -1 : mp_obj_get_int(a[3]);
    mp_obj_t got[2] = { mp_const_none, mp_obj_new_dict(0) };
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    rc = moy_journal_look(cart, redo, files, nf, at, look_text, &got[1], &b);
    GUARD_END
    if (rc < 0) {
        raise_rc(-rc);
    }
    if (rc == 0) {
        return mp_const_none;
    }
    got[0] = take(&b, 1);
    return mp_obj_new_tuple(2, got);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_journal_look_obj, 4, 4, mod_journal_look);

static mp_obj_t mod_journal_can(size_t n_args, const mp_obj_t *a) {
    const char *cart = path_arg(a[0]);
    size_t nf;
    const char *const *files = file_list(a[2], &nf);
    int ok = 0;
    mp_int_t which = mp_obj_get_int(a[1]);
    int64_t at = a[3] == mp_const_none ? -1 : mp_obj_get_int(a[3]);
    GUARD_BEGIN
    ok = moy_journal_can(cart, which == 2 ? 2 : which != 0, files, nf, at);
    GUARD_END
    return which == 2 ? MP_OBJ_NEW_SMALL_INT(ok) : mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_journal_can_obj, 4, 4, mod_journal_can);

static mp_obj_t mod_journal_compact(mp_obj_t cart_o) {
    const char *cart = path_arg(cart_o);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_journal_compact(cart);
    GUARD_END
    if (rc < 0) {
        raise_rc(-rc);
    }
    return MP_OBJ_NEW_SMALL_INT(rc);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_journal_compact_obj, mod_journal_compact);

static int list_ent(void *ctx, uint32_t seq, const char *line, size_t n) {
    (void)seq;
    mp_obj_list_append(*(mp_obj_t *)ctx, json_obj(line, line + n, 1u));
    return 0;
}

static mp_obj_t mod_journal_list(mp_obj_t cart_o, mp_obj_t file_o) {
    const char *cart = path_arg(cart_o);
    const char *file = file_o == mp_const_none ? NULL : mp_obj_str_get_str(file_o);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_journal_list(cart, file, list_ent, &out);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_journal_list_obj, mod_journal_list);

static mp_obj_t mod_journal_snap(mp_obj_t cart_o, mp_obj_t seq) {
    const char *cart = path_arg(cart_o);
    uint32_t s = (uint32_t)mp_obj_get_int(seq);
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    rc = moy_journal_snap(cart, s, &b);
    GUARD_END
    if (rc == MOY_FS_NONE) {
        return mp_const_none;
    }
    if (rc) {
        raise_rc(rc);
    }
    return take(&b, 1);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_journal_snap_obj, mod_journal_snap);

static mp_obj_t mod_journal_restore(mp_obj_t cart_o, mp_obj_t seq, mp_obj_t ts) {
    const char *cart = path_arg(cart_o);
    uint32_t s = (uint32_t)mp_obj_get_int(seq), out = 0;
    int64_t t = mp_obj_get_int(ts);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_journal_restore(cart, s, t, &out);
    GUARD_END
    if (rc == MOY_FS_NONE) {
        return mp_const_none;
    }
    if (rc) {
        raise_rc(rc);
    }
    return out ? mp_obj_new_int_from_uint(out) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_journal_restore_obj, mod_journal_restore);

static mp_obj_t mod_graduate(mp_obj_t cart_o, mp_obj_t value) {
    const char *cart = path_arg(cart_o);
    int done = 0;
    GUARD_BEGIN
    done = moy_journal_graduate(cart, mp_obj_is_true(value));
    GUARD_END
    return mp_obj_new_bool(done);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_graduate_obj, mod_graduate);
#endif

// -- a cart as it travels ------------------------------------------------------------------

static mp_obj_t mod_skip(mp_obj_t name, mp_obj_t history) {
    size_t n;
    const char *s = mp_obj_str_get_data(name, &n);
    return mp_obj_new_bool(moy_store_skip(s, n, mp_obj_is_true(history)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_skip_obj, mod_skip);

// pack(cart, folder, dest, history) -> files written
static mp_obj_t mod_pack(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    const char *cart = path_arg(args[0]), *dest = path_arg(args[2]);
    const char *folder = mp_obj_str_get_str(args[1]);
    int history = mp_obj_is_true(args[3]);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_pack(cart, folder, dest, history);
    GUARD_END
    if (rc < 0) {
        raise_rc(-rc);
    }
    return MP_OBJ_NEW_SMALL_INT(rc);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_pack_obj, 4, 4, mod_pack);

static void pack_unread(void *ctx, const char *rel) {
    mp_obj_list_append(MP_OBJ_FROM_PTR(ctx), mp_obj_new_str(rel, strlen(rel)));
}

// pack_paths(base, rels, folder, dest, history[, unread]) -> files written;
// `unread`, a list, gets the paths of what would not read, else the error is
// raised
static mp_obj_t mod_pack_paths(size_t n_args, const mp_obj_t *args) {
    int lax = n_args > 5 && args[5] != mp_const_none;
    const char *base = path_arg(args[0]), *dest = path_arg(args[3]);
    const char *folder = mp_obj_str_get_str(args[2]);
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(args[1], &n, &items);
    const char **rels = m_new(const char *, n ? n : 1u);
    for (size_t i = 0; i < n; i++) {
        rels[i] = mp_obj_str_get_str(items[i]);
    }
    int history = mp_obj_is_true(args[4]);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_pack_paths(base, rels, n, folder, dest, history, lax ? pack_unread : NULL,
                        lax ? MP_OBJ_TO_PTR(args[5]) : NULL);
    GUARD_END
    m_del(const char *, rels, n ? n : 1u);
    if (rc < 0) {
        raise_rc(-rc);
    }
    return MP_OBJ_NEW_SMALL_INT(rc);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_pack_paths_obj, 5, 6, mod_pack_paths);

// unpack(archive, dest, history=False) -> (files, top folder)
static mp_obj_t mod_unpack(size_t n_args, const mp_obj_t *args) {
    const char *a = path_arg(args[0]), *d = path_arg(args[1]);
    int history = n_args > 2 && mp_obj_is_true(args[2]);
    char top[128];
    int rc = 0;
    GUARD_BEGIN
    rc = moy_unpack_all(a, d, top, sizeof top, history);
    GUARD_END
    if (rc < 0) {
        raise_rc(-rc);
    }
    mp_obj_t t[2] = { MP_OBJ_NEW_SMALL_INT(rc), mp_obj_new_str(top, strlen(top)) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_unpack_obj, 2, 3, mod_unpack);

static mp_obj_t mod_adopt(mp_obj_t stage, mp_obj_t target) {
    const char *s = path_arg(stage), *t = path_arg(target);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_adopt(s, t);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_adopt_obj, mod_adopt);

static mp_obj_t mod_rmtree(mp_obj_t path) {
    const char *p = path_arg(path);
    GUARD_BEGIN
    moy_cat_rmtree(p);
    GUARD_END
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_rmtree_obj, mod_rmtree);

static mp_obj_t mod_copy_files(mp_obj_t src, mp_obj_t dst, mp_obj_t main) {
    const char *s = path_arg(src), *d = path_arg(dst), *m = mp_obj_str_get_str(main);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_cat_copy(s, d, m);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_copy_files_obj, mod_copy_files);

// -- the shelf's record (moy_shelf.h) ---------------------------------------------------

// shelf_record(root) -> the record's text, or None when there is none.
static mp_obj_t mod_shelf_record(mp_obj_t root) {
    const char *r = path_arg(root);
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    rc = moy_shelf_record(r, &b);
    GUARD_END
    if (rc == MOY_FS_NONE) {
        return mp_const_none;
    }
    if (rc) {
        raise_rc(rc);
    }
    return take(&b, 1);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_shelf_record_obj, mod_shelf_record);

// shelf_without(root, folder) -> the record without `folder`, or None when it
// does not hold it.
static mp_obj_t mod_shelf_without(mp_obj_t root, mp_obj_t folder) {
    const char *r = path_arg(root), *f = mp_obj_str_get_str(folder);
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    rc = moy_shelf_without(r, f, &b);
    GUARD_END
    if (rc == MOY_FS_NONE) {
        return mp_const_none;
    }
    if (rc) {
        raise_rc(rc);
    }
    return take(&b, 1);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_shelf_without_obj, mod_shelf_without);

// shelf_remove(root, folder, text) -> None: `folder` off the shelf, `text`
// (or None) the record without it.
static mp_obj_t mod_shelf_remove(mp_obj_t root, mp_obj_t folder, mp_obj_t text) {
    const char *r = path_arg(root), *f = mp_obj_str_get_str(folder), *t = NULL;
    size_t n = 0;
    if (text != mp_const_none) {
        t = mp_obj_str_get_data(text, &n);
    }
    int rc = 0;
    GUARD_BEGIN
    rc = moy_shelf_remove(r, f, t, n);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_shelf_remove_obj, mod_shelf_remove);

// shelf_take(root, folder) -> the path `folder` was renamed to under install/.
static mp_obj_t mod_shelf_take(mp_obj_t root, mp_obj_t folder) {
    const char *r = path_arg(root), *f = mp_obj_str_get_str(folder);
    char gone[MOY_SHELF_PATH];
    int rc = 0;
    GUARD_BEGIN
    rc = moy_shelf_take(r, f, gone, sizeof gone);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_obj_new_str(gone, strlen(gone));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_shelf_take_obj, mod_shelf_take);

// shelf_written(root, folder) -> the folder of the files that cart wrote.
static mp_obj_t mod_shelf_written(mp_obj_t root, mp_obj_t folder) {
    const char *r = path_arg(root), *f = mp_obj_str_get_str(folder);
    char out[MOY_SHELF_PATH];
    int rc = moy_shelf_written(r, f, out, sizeof out);
    if (rc) {
        raise_rc(rc);
    }
    return mp_obj_new_str(out, strlen(out));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_shelf_written_obj, mod_shelf_written);

// shelf_find(root, ident) -> the folder of the entry `ident` names, or None.
static mp_obj_t mod_shelf_find(mp_obj_t root, mp_obj_t ident) {
    const char *r = path_arg(root), *i = mp_obj_str_get_str(ident);
    char folder[MOY_SHELF_PATH];
    int rc = 0;
    GUARD_BEGIN
    rc = moy_shelf_find(r, i, folder, sizeof folder);
    GUARD_END
    if (rc == MOY_FS_NONE) {
        return mp_const_none;
    }
    if (rc) {
        raise_rc(rc);
    }
    return mp_obj_new_str(folder, strlen(folder));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_shelf_find_obj, mod_shelf_find);

// -- the removal record (moy_removed.h) ------------------------------------------------

// removed_load(root) -> the record's folders, one a line, each ending in "\n".
static mp_obj_t mod_removed_load(mp_obj_t root) {
    const char *r = path_arg(root);
    moy_buf_t b = { NULL, 0 };
    int rc = 0;
    GUARD_BEGIN
    rc = moy_removed_load(r, &b);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return take(&b, 1);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_removed_load_obj, mod_removed_load);

// removed_note(root, folder) -> whether `folder` was recorded now.
static mp_obj_t mod_removed_note(mp_obj_t root, mp_obj_t folder) {
    const char *r = path_arg(root), *f = mp_obj_str_get_str(folder);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_removed_note(r, f);
    GUARD_END
    if (rc == MOY_FS_NONE) {
        return mp_const_false;
    }
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_removed_note_obj, mod_removed_note);

// removed_drop(root, folder) -> whether the record held `folder`.
static mp_obj_t mod_removed_drop(mp_obj_t root, mp_obj_t folder) {
    const char *r = path_arg(root), *f = mp_obj_str_get_str(folder);
    int rc = 0;
    GUARD_BEGIN
    rc = moy_removed_drop(r, f);
    GUARD_END
    if (rc == MOY_FS_NONE) {
        return mp_const_false;
    }
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_removed_drop_obj, mod_removed_drop);

// canon(text): what json.dumps(json.loads(text)) writes, the C's way.
static mp_obj_t mod_canon(mp_obj_t text) {
    size_t n;
    const char *t = mp_obj_str_get_data(text, &n);
    const char *s = moy_json_ws(t, t + n);
    const char *e = moy_json_value(s, t + n, 1u);
    if (e == NULL || moy_json_ws(e, t + n) != t + n) {
        mp_raise_ValueError(MP_ERROR_TEXT("syntax error in JSON"));
    }
    size_t k = moy_json_canon(s, e, NULL, 0);
    if (k == MOY_JSON_DEEP) {
        mp_raise_ValueError(MP_ERROR_TEXT("JSON nested too deep"));
    }
    vstr_t vs;
    vstr_init_len(&vs, k);
    moy_json_canon(s, e, vs.buf, k);
    return mp_obj_new_str_from_vstr(&vs);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_canon_obj, mod_canon);

// loads(text): json.loads, through the store's scanner.
static mp_obj_t mod_loads(mp_obj_t text) {
    size_t n;
    const char *t = mp_obj_str_get_data(text, &n);
    const char *s = moy_json_ws(t, t + n);
    const char *e = moy_json_value(s, t + n, 1u);
    if (e == NULL || moy_json_ws(e, t + n) != t + n) {
        mp_raise_ValueError(MP_ERROR_TEXT("syntax error in JSON"));
    }
    return json_obj(s, e, 1u);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_loads_obj, mod_loads);

// -- the seed -------------------------------------------------------------------------------

// seed(root, roster, present, progress, ns): the packed roster's carts written
// into `root` where `present` ({folder: version}, the scan's) lacks them or
// holds an older version; `progress(index, total, title)` before each, dropped
// once it raises. The folders written, in roster order.
static mp_obj_t mod_seed(size_t n_args, const mp_obj_t *args) {
    const char *root = path_arg(args[0]);
    size_t total;
    mp_obj_t *items;
    mp_obj_get_array(args[1], &total, &items);
    mp_obj_t present = args[2];
    mp_obj_t progress = n_args > 3 ? args[3] : mp_const_none;
    const char *ns = n_args > 4 && args[4] != mp_const_none ? mp_obj_str_get_str(args[4]) : NULL;
    mp_obj_t wrote = mp_obj_new_list(0, NULL);
    for (size_t i = 0; i < total; i++) {
        mp_obj_t *ent;
        mp_obj_get_array_fixed_n(items[i], 3, &ent);
        size_t tn;
        const char *title = mp_obj_str_get_data(ent[0], &tn);
        if (progress != mp_const_none) {
            nlr_buf_t nlr;
            if (nlr_push(&nlr) == 0) {
                mp_obj_t a[3] = { MP_OBJ_NEW_SMALL_INT(i), MP_OBJ_NEW_SMALL_INT(total), ent[0] };
                mp_call_function_n_kw(progress, 3, 0, a);
                nlr_pop();
            } else {
                progress = mp_const_none;
            }
        }
        size_t fn = moy_cat_folder(title, tn, ns, NULL, 0);
        vstr_t folder;
        vstr_init_len(&folder, fn);
        moy_cat_folder(title, tn, ns, folder.buf, fn + 1u);
        mp_obj_t fobj = mp_obj_new_str_from_vstr(&folder);
        mp_map_elem_t *had = mp_map_lookup(mp_obj_dict_get_map(present), fobj, MP_MAP_LOOKUP);
        if (had != NULL && mp_binary_op(MP_BINARY_OP_LESS_EQUAL,
                                        mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_int), ent[1]),
                                        had->value) == mp_const_true) {
            continue;
        }
        mp_buffer_info_t bi;
        mp_get_buffer_raise(ent[2], &bi, MP_BUFFER_READ);
        const char *f = mp_obj_str_get_str(fobj);
        int rc = 0;
        GUARD_BEGIN
        moy_buf_t text = { NULL, 0 };
        char d[MOY_SHELF_PATH];
        // one a person changed is asked at every start: before its seed is inflated
        int kept = had != NULL && snprintf(d, sizeof d, "%s/%s", root, f) < (int)sizeof d
                   && moy_seed_changed(d);
        rc = kept ? 0 : moy_seed_inflate(bi.buf, bi.len, &text);
        if (rc == 0 && !kept) {
            rc = moy_seed_write(root, f, text.p, text.n);
            rc = rc < 0 ? -rc : rc == 1 ? -1 : 0;
        }
        moy_buf_free(&text);
        GUARD_END
        if (rc == -1) {
            mp_obj_list_append(wrote, fobj);
        } else if (rc) {
            raise_rc(rc);
        }
    }
    return wrote;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_seed_obj, 3, 5, mod_seed);

// seed_version(path): the version of the cart in the folder `path`, or None
// when its manifest does not read as one (moy_seed_version).
static mp_obj_t mod_seed_version(mp_obj_t path) {
    const char *p = path_arg(path);
    int64_t v = 0;
    int whole = 0;
    GUARD_BEGIN
    whole = moy_seed_version(p, &v);
    GUARD_END
    return whole ? mp_obj_new_int_from_ll(v) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_seed_version_obj, mod_seed_version);

// seed_room(path, version): whether a seed at `version` is written into the
// cart folder `path`, the folder made ready for it when it is (moy_seed_room).
static mp_obj_t mod_seed_room(mp_obj_t path, mp_obj_t version) {
    const char *p = path_arg(path);
    int64_t v = (int64_t)mp_obj_get_ll(version);
    int room = 0;
    GUARD_BEGIN
    room = moy_seed_room(p, v);
    GUARD_END
    return mp_obj_new_bool(room);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_seed_room_obj, mod_seed_room);

// seed_changed(path): whether a person changed the cart in the folder `path`
// (moy_seed_changed).
static mp_obj_t mod_seed_changed(mp_obj_t path) {
    const char *p = path_arg(path);
    int yes = 0;
    GUARD_BEGIN
    yes = moy_seed_changed(p);
    GUARD_END
    return mp_obj_new_bool(yes);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_seed_changed_obj, mod_seed_changed);

// folder(title, ns): the folder a cart named `title` is stored in (moy_cat_folder).
static mp_obj_t mod_folder(mp_obj_t title, mp_obj_t ns) {
    size_t tn;
    const char *t = mp_obj_str_get_data(title, &tn);
    const char *n = ns != mp_const_none ? mp_obj_str_get_str(ns) : NULL;
    size_t fn = moy_cat_folder(t, tn, n, NULL, 0);
    vstr_t vs;
    vstr_init_len(&vs, fn);
    moy_cat_folder(t, tn, n, vs.buf, fn + 1u);
    return mp_obj_new_str_from_vstr(&vs);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_folder_obj, mod_folder);

static mp_obj_t mod_mem(void) {
    mp_obj_t t[2] = { mp_obj_new_int_from_uint(mem_now),
                      mp_obj_new_int_from_uint(mem_high) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_mem_obj, mod_mem);

// lock_stats(reset=False) -> (holds, longest hold, longest wait, the VM's task's
// longest wait, waits), the times in microseconds: the store's lock's meter
// (moy_vol.h, THE STORE'S LOCK).
static mp_obj_t mod_lock_stats(size_t n_args, const mp_obj_t *args) {
    moy_store_lock_stats_t st;
    moy_store_lock_stats(&st, n_args > 0 && mp_obj_is_true(args[0]));
    mp_obj_t t[5] = { mp_obj_new_int_from_uint(st.holds), mp_obj_new_int_from_uint(st.hold_us),
                      mp_obj_new_int_from_uint(st.wait_us), mp_obj_new_int_from_uint(st.vm_wait_us),
                      mp_obj_new_int_from_uint(st.waits) };
    return mp_obj_new_tuple(5, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_lock_stats_obj, 0, 1, mod_lock_stats);

// A cart's pmem (moy_pmem.h) through THE SAVER (moy_save.h). Its cells
// are a buffer of 256 int32 (widgets.Pmem's, a moy_mem Buf of 1024 bytes).
// pmem_read(path, cells) fills `cells` with its newest valid record, all zero
// with none. pmem_save(path, cells) hands cells (that buffer, or a sequence
// of up to 256 ints, the rest zero) to the saver, which queues it or writes
// it now. pmem_cell(cells, i[, v]) is pmem(i[, v]) over the buffer: cell i,
// or True when writing v (its low 32 bits, signed) changed it. save_wait(
// path=None) waits, the VM let go, until no save of `path` (of any) is queued
// or being written. save_stats(reset=False) -> (saves, errors, replaced, last
// us, longest us, saves written on the caller's task, busy slots).
static int32_t *pmem_cells(mp_obj_t cells, mp_uint_t flags) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(cells, &b, flags);
    if (b.len < MOY_PMEM_CELLS * sizeof(int32_t)) {
        mp_raise_ValueError(MP_ERROR_TEXT("pmem: cells are 1024 bytes"));
    }
    return (int32_t *)b.buf;
}

static mp_obj_t mod_pmem_read(mp_obj_t path, mp_obj_t cells) {
    const char *p = path_arg(path);
    int32_t *c = pmem_cells(cells, MP_BUFFER_WRITE);
    GUARD_BEGIN
    table_sync(0);
    moy_pmem_read(p, c);
    GUARD_END
    return cells;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_pmem_read_obj, mod_pmem_read);

static mp_obj_t mod_pmem_cell(size_t n_args, const mp_obj_t *args) {
    if (n_args < 3) {
        return mp_obj_new_int(moy_pmem_get(pmem_cells(args[0], MP_BUFFER_READ),
                                           mp_obj_get_int(args[1])));
    }
    return mp_obj_new_bool(moy_pmem_set(pmem_cells(args[0], MP_BUFFER_WRITE),
                                        mp_obj_get_int(args[1]),
                                        mp_obj_get_int_truncated(args[2])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_pmem_cell_obj, 2, 3, mod_pmem_cell);

static mp_obj_t mod_pmem_save(mp_obj_t path, mp_obj_t cells) {
    const char *p = path_arg(path);
    int32_t c[MOY_PMEM_CELLS] = { 0 };
    mp_buffer_info_t b;
    if (mp_get_buffer(cells, &b, MP_BUFFER_READ)) {
        memcpy(c, b.buf, b.len < sizeof c ? b.len : sizeof c);
    } else {
        size_t n;
        mp_obj_t *items;
        mp_obj_get_array(cells, &n, &items);
        for (size_t i = 0; i < n && i < MOY_PMEM_CELLS; i++) {
            c[i] = (int32_t)mp_obj_get_int_truncated(items[i]);
        }
    }
    int rc = 0;
    GUARD_BEGIN
    table_sync(0);
    rc = moy_save_pmem(p, c);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_pmem_save_obj, mod_pmem_save);

static mp_obj_t mod_save_wait(size_t n_args, const mp_obj_t *args) {
    const char *p = n_args > 0 && args[0] != mp_const_none ? path_arg(args[0]) : NULL;
    MP_THREAD_GIL_EXIT();
    moy_save_wait(p);
    MP_THREAD_GIL_ENTER();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_save_wait_obj, 0, 1, mod_save_wait);

// save_hush(ms): moy_vol.h, THE HUSH.
#ifdef MOY_SAVE_HUSH_MS
static mp_obj_t mod_save_hush(mp_obj_t ms) {
    moy_store_hush((uint32_t)mp_obj_get_int(ms));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_save_hush_obj, mod_save_hush);
#endif

// save_file(path, text) hands a file's whole text (a str or a buffer) to the
// saver, which publishes it (moy_save.h's moy_save_file) or writes it now;
// save_busy(path) -> whether a save of `path` is queued or being written;
// save_failed(path) -> whether the saver's last write of `path` failed.
static mp_obj_t mod_save_file(mp_obj_t path, mp_obj_t data) {
    const char *p = path_arg(path);
    mp_buffer_info_t bi;
    mp_get_buffer_raise(data, &bi, MP_BUFFER_READ);
    int rc = 0;
    GUARD_BEGIN
    table_sync(0);
    rc = moy_save_file(p, bi.buf, bi.len);
    GUARD_END
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_save_file_obj, mod_save_file);

// save_step(cart, group, files, how, ts, step, at, set, note, exact): one save of
// a cart's files, moy_save.h's moy_save_step; `files` are (name, text | None to
// remove it, whether it has an entry). save_steps() -> [(group, the step before
// it, its first entry, errno)] of the ones done since the last call.
static mp_obj_t mod_save_step(size_t n_args, const mp_obj_t *a) {
    const char *cart = path_arg(a[0]);
    uint32_t group = (uint32_t)mp_obj_get_int(a[1]);
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(a[2], &n, &items);
    if (n > MOY_JSAVE_FILES) {
        mp_raise_ValueError(NULL);
    }
    moy_jfile_t f[MOY_JSAVE_FILES];
    for (size_t i = 0; i < n; i++) {
        mp_obj_t *t;
        mp_obj_get_array_fixed_n(items[i], 3, &t);
        f[i].file = mp_obj_str_get_str(t[0]);
        f[i].n = 0;
        f[i].data = t[1] == mp_const_none ? NULL : text_arg(t[1], &f[i].n);
        f[i].step = mp_obj_is_true(t[2]);
    }
    int how = mp_obj_get_int(a[3]), rc = 0;
    moy_jstep_t st = step_args(a + 4);
    GUARD_BEGIN
    table_sync(0);
    rc = moy_save_step(cart, group, f, n, how, &st, 0);
    GUARD_END
    if (rc) {
        MP_THREAD_GIL_EXIT();
        moy_save_wait(cart);
        MP_THREAD_GIL_ENTER();
        GUARD_BEGIN
        rc = moy_save_step(cart, group, f, n, how, &st, 1);
        GUARD_END
    }
    if (rc) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_save_step_obj, 10, 10, mod_save_step);

static mp_obj_t mod_save_steps(void) {
    moy_save_done_t d[MOY_SAVE_DONE];
    size_t n = moy_save_steps(d, MOY_SAVE_DONE);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (size_t i = 0; i < n; i++) {
        mp_obj_t t[4] = { mp_obj_new_int_from_uint(d[i].group),
                          mp_obj_new_int_from_uint(d[i].opened),
                          mp_obj_new_int_from_uint(d[i].seq), MP_OBJ_NEW_SMALL_INT(d[i].rc) };
        mp_obj_list_append(out, mp_obj_new_tuple(4, t));
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_save_steps_obj, mod_save_steps);

// A program tree (dicts with str keys, lists, scalars) as an edit needs it,
// within a frame: tree_text(tree) is its json.dumps in a Text, tree_is(tree,
// text) whether a text is that, and tree_clone(tree) a copy that shares no
// dict or list with it. text_of(parts, sep) is sep.join(parts) in one.

// Text: bytes in the kept PSRAM, outside the gc heap, which never holds a whole
// program's text. Read through the buffer protocol; its last reference gone, the
// collector gives them back.
typedef struct {
    mp_obj_base_t base;
    moy_sb_t b;
} text_obj_t;

static void *text_alloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE);
}

static void text_release(void *p, size_t n) {
    (void)n;
    moy_kfree(p);
}

static const moy_htab_mem_t TEXT_MEM = { text_alloc, text_release };

static mp_int_t text_get_buffer(mp_obj_t self_in, mp_buffer_info_t *info, mp_uint_t flags) {
    text_obj_t *t = MP_OBJ_TO_PTR(self_in);
    if (flags & MP_BUFFER_WRITE) {
        return 1;
    }
    info->buf = t->b.p;
    info->len = t->b.n;
    info->typecode = 'B';
    return 0;
}

static mp_obj_t text_unary_op(mp_unary_op_t op, mp_obj_t self_in) {
    text_obj_t *t = MP_OBJ_TO_PTR(self_in);
    return op == MP_UNARY_OP_LEN ? MP_OBJ_NEW_SMALL_INT(t->b.n) : MP_OBJ_NULL;
}

// `word in text`, a str of it.
static mp_obj_t text_binary_op(mp_binary_op_t op, mp_obj_t self_in, mp_obj_t word) {
    if (op != MP_BINARY_OP_CONTAINS || !mp_obj_is_str(word)) {
        return MP_OBJ_NULL;
    }
    text_obj_t *t = MP_OBJ_TO_PTR(self_in);
    size_t n;
    const char *w = mp_obj_str_get_data(word, &n), *p = t->b.p, *e = p + t->b.n;
    if (n == 0) {
        return mp_const_true;
    }
    while ((size_t)(e - p) >= n && (p = memchr(p, w[0], (size_t)(e - p) - n + 1)) != NULL) {
        if (memcmp(p, w, n) == 0) {
            return mp_const_true;
        }
        p++;
    }
    return mp_const_false;
}

static mp_obj_t text_del(mp_obj_t self_in) {
    moy_sb_free(&((text_obj_t *)MP_OBJ_TO_PTR(self_in))->b);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(text_del_obj, text_del);

static const mp_rom_map_elem_t text_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&text_del_obj) },
};
static MP_DEFINE_CONST_DICT(text_locals, text_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    text_type, MP_QSTR_Text, MP_TYPE_FLAG_NONE,
    buffer, text_get_buffer,
    unary_op, text_unary_op,
    binary_op, text_binary_op,
    locals_dict, &text_locals
    );

// A tree's text on its way: into `to`, or against the `n` bytes at `is`.
typedef struct {
    moy_sb_t *to;
    const char *is;
    size_t n;
    int differs;
} tree_out_t;

static void tree_add(tree_out_t *o, const char *s, size_t n) {
    if (o->to != NULL) {
        moy_sb_put(o->to, s, n);
    } else if (o->differs || n > o->n || memcmp(o->is, s, n) != 0) {
        o->differs = 1;
    } else {
        o->is += n;
        o->n -= n;
    }
}

static void tree_str(tree_out_t *v, mp_obj_t o) {
    size_t n;
    const char *s = mp_obj_str_get_data(o, &n), *e = s + n;
    tree_add(v, "\"", 1);
    while (s < e) {
        const char *r = s;
        while (r < e && (unsigned char)*r >= 32 && *r != '"' && *r != '\\') {
            r++;
        }
        tree_add(v, s, (size_t)(r - s));
        if (r < e) {
            char u[8];
            unsigned char ch = (unsigned char)*r++;
            int k = ch == '"' || ch == '\\' ? snprintf(u, sizeof u, "\\%c", ch)
                    : ch == '\n' ? snprintf(u, sizeof u, "\\n")
                    : ch == '\r' ? snprintf(u, sizeof u, "\\r")
                    : ch == '\t' ? snprintf(u, sizeof u, "\\t")
                    : snprintf(u, sizeof u, "\\u%04x", ch);
            tree_add(v, u, (size_t)k);
        }
        s = r;
    }
    tree_add(v, "\"", 1);
}

static void tree_put(tree_out_t *v, mp_obj_t o) {
    MP_STACK_CHECK();
    if (mp_obj_is_str(o)) {
        tree_str(v, o);
    } else if (mp_obj_is_type(o, &mp_type_list)) {
        size_t n;
        mp_obj_t *items;
        mp_obj_list_get(o, &n, &items);
        tree_add(v, "[", 1);
        for (size_t i = 0; i < n && !v->differs; i++) {
            if (i) {
                tree_add(v, ", ", 2);
            }
            tree_put(v, items[i]);
        }
        tree_add(v, "]", 1);
    } else if (mp_obj_is_type(o, &mp_type_dict)) {
        const mp_map_t *m = mp_obj_dict_get_map(o);
        int first = 1;
        tree_add(v, "{", 1);
        for (size_t i = 0; i < m->alloc && !v->differs; i++) {
            if (mp_map_slot_is_filled(m, i)) {
                if (!first) {
                    tree_add(v, ", ", 2);
                }
                first = 0;
                tree_str(v, m->table[i].key);
                tree_add(v, ": ", 2);
                tree_put(v, m->table[i].value);
            }
        }
        tree_add(v, "}", 1);
    } else {
        mp_print_t pr = { v, (mp_print_strn_t)tree_add };
        mp_obj_print_helper(&pr, o, PRINT_JSON);
    }
}

static mp_obj_t mod_tree_text(mp_obj_t tree) {
    text_obj_t *t = mp_obj_malloc_with_finaliser(text_obj_t, &text_type);
    t->b = moy_sb_grown(&TEXT_MEM);
    tree_out_t o = { .to = &t->b };
    char *p = NULL;
    for (int again = 0; p == NULL; again = 1) {
        tree_put(&o, tree);
        if (!t->b.failed && (p = text_alloc(t->b.n)) != NULL) {
            break;
        }
        moy_sb_free(&t->b);
        if (again) {
            mp_raise_type(&mp_type_MemoryError);
        }
        gc_collect();           // the texts nothing references give theirs back
    }
    memcpy(p, t->b.p, t->b.n);  // held at its length
    size_t n = t->b.n;
    moy_sb_free(&t->b);
    t->b.p = p;
    t->b.n = t->b.cap = n;
    return MP_OBJ_FROM_PTR(t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_tree_text_obj, mod_tree_text);

static mp_obj_t mod_text_of(mp_obj_t parts, mp_obj_t sep_o) {
    size_t n, nsep, all = 0;
    mp_obj_t *items;
    const char *sep = mp_obj_str_get_data(sep_o, &nsep);
    mp_obj_get_array(parts, &n, &items);
    for (size_t i = 0; i < n; i++) {
        size_t len;
        mp_obj_str_get_data(items[i], &len);
        all += len + (i ? nsep : 0);
    }
    text_obj_t *t = mp_obj_malloc_with_finaliser(text_obj_t, &text_type);
    t->b = moy_sb_grown(&TEXT_MEM);
    char *p = text_alloc(all + 1);
    if (p == NULL) {
        gc_collect();           // the texts nothing references give theirs back
        if ((p = text_alloc(all + 1)) == NULL) {
            mp_raise_type(&mp_type_MemoryError);
        }
    }
    t->b.p = p;
    t->b.n = all;
    t->b.cap = all + 1;
    for (size_t i = 0; i < n; i++) {
        size_t len;
        const char *s = mp_obj_str_get_data(items[i], &len);
        if (i) {
            memcpy(p, sep, nsep);
            p += nsep;
        }
        memcpy(p, s, len);
        p += len;
    }
    *p = 0;
    return MP_OBJ_FROM_PTR(t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_text_of_obj, mod_text_of);

static mp_obj_t mod_tree_is(mp_obj_t tree, mp_obj_t text) {
    size_t n;
    const char *s = text_arg(text, &n);
    tree_out_t o = { .is = s, .n = n };
    tree_put(&o, tree);
    return mp_obj_new_bool(!o.differs && o.n == 0);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_tree_is_obj, mod_tree_is);

static mp_obj_t mod_tree_clone(mp_obj_t o) {
    MP_STACK_CHECK();
    if (mp_obj_is_type(o, &mp_type_list)) {
        size_t n;
        mp_obj_t *items;
        mp_obj_list_get(o, &n, &items);
        mp_obj_t l = mp_obj_new_list(n, NULL);
        mp_obj_t *to;
        size_t k;
        mp_obj_list_get(l, &k, &to);
        for (size_t i = 0; i < n; i++) {
            to[i] = mp_const_none;      // the collector may look before it is whole
        }
        for (size_t i = 0; i < n; i++) {
            to[i] = mod_tree_clone(items[i]);
        }
        return l;
    }
    if (mp_obj_is_type(o, &mp_type_dict)) {
        const mp_map_t *m = mp_obj_dict_get_map(o);
        mp_obj_t d = mp_obj_new_dict(m->used);
        for (size_t i = 0; i < m->alloc; i++) {
            if (mp_map_slot_is_filled(m, i)) {
                mp_obj_dict_store(d, m->table[i].key, mod_tree_clone(m->table[i].value));
            }
        }
        return d;
    }
    return o;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_tree_clone_obj, mod_tree_clone);

static mp_obj_t mod_save_busy(mp_obj_t path) {
    return mp_obj_new_bool(moy_save_busy(path_arg(path)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_save_busy_obj, mod_save_busy);

static mp_obj_t mod_save_failed(mp_obj_t path) {
    return mp_obj_new_bool(moy_save_failed(path_arg(path)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_save_failed_obj, mod_save_failed);

static mp_obj_t mod_save_stats(size_t n_args, const mp_obj_t *args) {
    moy_save_stats_t st;
    moy_save_stats(&st, n_args > 0 && mp_obj_is_true(args[0]));
    mp_obj_t t[7] = { mp_obj_new_int_from_uint(st.saves), mp_obj_new_int_from_uint(st.errors),
                      mp_obj_new_int_from_uint(st.replaced), mp_obj_new_int_from_uint(st.last_us),
                      mp_obj_new_int_from_uint(st.max_us), mp_obj_new_int_from_uint(st.now),
                      mp_obj_new_int_from_uint(st.busy) };
    return mp_obj_new_tuple(7, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_save_stats_obj, 0, 1, mod_save_stats);

// ops(reset=False) -> {operation: (count, us)} on every volume (moy_vol.h).
static mp_obj_t mod_ops(size_t n_args, const mp_obj_t *args) {
    moy_vol_op_t op[MOY_VOL_OPS];
    size_t n = moy_vol_ops(op, n_args > 0 && mp_obj_is_true(args[0]));
    mp_obj_t out = mp_obj_new_dict(n);
    for (size_t i = 0; i < n; i++) {
        mp_obj_t t[2] = { mp_obj_new_int_from_uint(op[i].n), mp_obj_new_int_from_uint(op[i].us) };
        mp_obj_dict_store(out, mp_obj_new_str(op[i].name, strlen(op[i].name)),
                          mp_obj_new_tuple(2, t));
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_ops_obj, 0, 1, mod_ops);

// The pmem log (moy_plog.h). pmem_tidy() -> 1 when it wrote a logged path
// back to its file or erased a sector, 0 when nothing is left: one step, what
// an idle frame calls. pmem_log(reset=False) -> (sectors, blank, alive,
// appends, erases, erases on the save path, write-backs, refused); sectors
// is 0 where there is no log.
static mp_obj_t mod_pmem_tidy(void) {
    int did = 0;
    GUARD_BEGIN
    table_sync(0);
    did = moy_pmem_tidy();
    GUARD_END
    return MP_OBJ_NEW_SMALL_INT(did);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_pmem_tidy_obj, mod_pmem_tidy);

// pmem_settle(path): the newest saves under `path` put in their files, which
// a copy of them then holds.
static mp_obj_t mod_pmem_settle(mp_obj_t path) {
    const char *p = path_arg(path);
    GUARD_BEGIN
    table_sync(0);
    moy_pmem_settle(p);
    GUARD_END
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_pmem_settle_obj, mod_pmem_settle);

static mp_obj_t mod_pmem_log(size_t n_args, const mp_obj_t *args) {
    moy_plog_stats_t st;
    moy_store_lock();
    moy_plog_stats(&st, n_args > 0 && mp_obj_is_true(args[0]));
    moy_store_unlock();
    mp_obj_t t[8] = { mp_obj_new_int_from_uint(st.sectors), mp_obj_new_int_from_uint(st.blank),
                      mp_obj_new_int_from_uint(st.alive), mp_obj_new_int_from_uint(st.appends),
                      mp_obj_new_int_from_uint(st.erases), mp_obj_new_int_from_uint(st.erases_now),
                      mp_obj_new_int_from_uint(st.settles), mp_obj_new_int_from_uint(st.refused) };
    return mp_obj_new_tuple(8, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_pmem_log_obj, 0, 1, mod_pmem_log);

#if defined(__unix__) && !defined(__EMSCRIPTEN__) && MICROPY_PY_THREAD
// THE TESTS' TASK: a thread of no VM working the store as a program's own task
// does, each op inside the store's gate (tests/test_store_tasks.py).
// task(dir, rounds) starts it: each round publishes <dir>/t<i>.txt, reads it
// back, renames it <dir>/r<i>.txt and reads that, and lists the folder.
// task(dir, -ms) walks instead: one op inside the gate that stats the folder
// entry after entry for `ms` milliseconds, yielding between entries
// (moy_store_yield), as a free-name search in a big folder does. A third
// argument picks one of two slots, so two tasks run at once.
// task_join([slot]) -> (rounds whole, the first failure's round, its errno,
// the gate's -1s): waits for it.
#include <pthread.h>
#include <time.h>

typedef struct {
    pthread_t t;
    void *volatile task;            // its thread's task, once it runs (moy_join)
    char dir[96];
    int rounds, ok, bad_at, bad_rc, refused, running;
} task_t;

static task_t s_task[2];

static int task_count(void *ctx, const char *name, size_t len, int is_dir, uint32_t size) {
    (void)name;
    (void)len;
    (void)is_dir;
    (void)size;
    (*(int *)ctx)++;
    return 0;
}

static int task_round(task_t *k, int i) {
    char a[128], b[128], text[48];
    snprintf(a, sizeof a, "%s/t%d.txt", k->dir, i);
    snprintf(b, sizeof b, "%s/r%d.txt", k->dir, i);
    int n = snprintf(text, sizeof text, "task round %d", i);
    int g = moy_vol_gate_enter(a);
    if (g < 0) {
        k->refused++;
        return MP_ENODEV;
    }
    moy_buf_t got = { NULL, 0 };
    int rc = moy_fs_publish(a, text, (size_t)n);
    if (rc == 0) {
        rc = moy_fs_read(a, NULL, &got);
    }
    if (rc == 0 && (got.n != (size_t)n || memcmp(got.p, text, (size_t)n) != 0)) {
        rc = MP_EIO;
    }
    moy_buf_free(&got);
    if (rc == 0) {
        moy_fs_remove(b);
        rc = moy_fs_rename(a, b);
    }
    if (rc == 0) {
        rc = moy_fs_read_file(b, 4096, &got);
        if (rc == 0 && (got.n != (size_t)n || memcmp(got.p, text, (size_t)n) != 0)) {
            rc = MP_EIO;
        }
        moy_buf_free(&got);
    }
    if (rc == 0) {
        moy_vol_t v;
        const char *rest;
        int seen = 0;
        rc = moy_vol_at(k->dir, &v, &rest);
        if (rc == 0) {
            rc = moy_vol_list(&v, rest, task_count, &seen);
        }
        if (rc == 0 && seen < 1) {
            rc = MP_ENOENT;
        }
    }
    moy_vol_gate_leave(g);
    return rc;
}

static void task_walk(task_t *k, int ms) {
    int g = moy_vol_gate_enter(k->dir);
    if (g < 0) {
        k->refused++;
        return;
    }
    int64_t end = (int64_t)moy_now_ms() + ms;
    while ((int64_t)moy_now_ms() < end) {
        moy_store_yield();
        moy_vol_stat_t st;
        if (moy_fs_stat(k->dir, &st) == 0) {
            k->ok++;
        }
        struct timespec nap = { 0, 1000000 };
        nanosleep(&nap, NULL);
    }
    moy_vol_gate_leave(g);
}

static void *task_run(void *arg) {
    task_t *k = arg;
#ifdef MOY_ON_BOARD
    k->task = xTaskGetCurrentTaskHandle();
#endif
    if (k->rounds < 0) {
        task_walk(k, -k->rounds);
        return NULL;
    }
    for (int i = 0; i < k->rounds; i++) {
        int rc = task_round(k, i);
        if (rc == 0) {
            k->ok++;
        } else if (k->bad_rc == 0) {
            k->bad_at = i;
            k->bad_rc = rc;
        }
    }
    return NULL;
}

static task_t *task_slot(size_t n_args, const mp_obj_t *args, size_t at) {
    mp_int_t k = n_args > at ? mp_obj_get_int(args[at]) : 0;
    if (k < 0 || k >= (mp_int_t)MP_ARRAY_SIZE(s_task)) {
        mp_raise_ValueError(MP_ERROR_TEXT("task slot"));
    }
    return &s_task[k];
}

static mp_obj_t mod_task(size_t n_args, const mp_obj_t *args) {
    task_t *k = task_slot(n_args, args, 2);
    if (k->running) {
        mp_raise_OSError(MP_EBUSY);
    }
    memset(k, 0, sizeof *k);
    snprintf(k->dir, sizeof k->dir, "%s", mp_obj_str_get_str(args[0]));
    k->rounds = mp_obj_get_int(args[1]);
    k->bad_at = -1;
    if (pthread_create(&k->t, NULL, task_run, k) != 0) {
        mp_raise_OSError(MP_EAGAIN);
    }
    k->running = 1;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_task_obj, 2, 3, mod_task);

static mp_obj_t mod_task_join(size_t n_args, const mp_obj_t *args) {
    task_t *k = task_slot(n_args, args, 0);
    if (k->running) {
        MP_THREAD_GIL_EXIT();
        moy_join(k->t, &k->task);
        MP_THREAD_GIL_ENTER();
        k->running = 0;
    }
    mp_obj_t t[4] = { MP_OBJ_NEW_SMALL_INT(k->ok), MP_OBJ_NEW_SMALL_INT(k->bad_at),
                      MP_OBJ_NEW_SMALL_INT(k->bad_rc), MP_OBJ_NEW_SMALL_INT(k->refused) };
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_task_join_obj, 0, 1, mod_task_join);
#define MOY_STORE_TASK 1
#endif

#if MICROPY_VFS_FAT
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(moy_store_card_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(moy_store_card_stats_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(moy_store_card_hold_obj);
#if defined(__unix__) && !defined(__EMSCRIPTEN__)
MP_DECLARE_CONST_FUN_OBJ_VAR(moy_store_card_ram_obj);
#define MOY_STORE_CARD_RAM 1
#endif
#endif

// The kernel's internal volume's VFS type (moy_kvfs.c), where it compiles.
#if MICROPY_VFS_LFS2 && ((defined(__has_include) && __has_include("esp_partition.h")) \
    || (defined(__unix__) && !defined(__EMSCRIPTEN__)))
#define MOY_STORE_KVFS 1
extern const mp_obj_type_t moy_kvfs_type;
#if !(defined(__has_include) && __has_include("esp_partition.h"))
// The unix port's medium, for the host's tests: the RAM image as bytes, and a
// new one loaded (None: formatted, its LittleFS `count` blocks when one is
// given and short of the image: the rest is the code area, moy_code.h). An
// image loads as a boot mounts it, with the give-back (moy_code.h, THE
// GIVE-BACK); kvol_load(img, False) mounts it alone.
int moy_kvol_ram_load(const uint8_t *img, size_t n, uint32_t count);
const uint8_t *moy_kvol_ram(size_t *n);
int32_t moy_kvol_ram_cut(int32_t at);

// kvol_cut(at) -> the writes the medium took since the last call: from now,
// the write numbered `at` (from 0) goes down half and none after it does, a
// power cut; -1 none.
static mp_obj_t mod_kvol_cut(mp_obj_t at) {
    return mp_obj_new_int(moy_kvol_ram_cut((int32_t)mp_obj_get_int(at)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_kvol_cut_obj, mod_kvol_cut);

static mp_obj_t mod_kvol_image(void) {
    size_t n;
    const uint8_t *p = moy_kvol_ram(&n);
    return p ? mp_obj_new_bytes(p, n) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_kvol_image_obj, mod_kvol_image);

static mp_obj_t mod_kvol_load(size_t n_args, const mp_obj_t *args) {
    int rc;
    mp_obj_t img = args[0];
    uint32_t count = n_args > 1 ? (uint32_t)mp_obj_get_int(args[1]) : 0u;
    if (img == mp_const_none) {
        rc = moy_kvol_ram_load(NULL, 0, count);
    } else {
        mp_buffer_info_t b;
        mp_get_buffer_raise(img, &b, MP_BUFFER_READ);
        rc = moy_kvol_ram_load(b.buf, b.len, n_args > 1 && !mp_obj_is_true(args[1]));
    }
    if (rc != 0) {
        mp_raise_OSError(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_kvol_load_obj, 1, 2, mod_kvol_load);

// kvol_ahead() -> one more block erased ahead, or False with none to erase.
static mp_obj_t mod_kvol_ahead(void) {
    return mp_obj_new_bool(moy_kvol_ahead());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_kvol_ahead_obj, mod_kvol_ahead);

// kvol_erases() -> littlefs's blocks erased on the medium so far.
uint32_t moy_kvol_ram_erases(void);
static mp_obj_t mod_kvol_erases(void) {
    return mp_obj_new_int_from_uint(moy_kvol_ram_erases());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_kvol_erases_obj, mod_kvol_erases);

// quiet_ms() -> how long no task but the saver has read or written a store.
static mp_obj_t mod_quiet_ms(void) {
    return mp_obj_new_int_from_uint(moy_store_quiet_ms());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_quiet_ms_obj, mod_quiet_ms);
#define MOY_STORE_KVOL_RAM 1
#endif
#endif

// kvol() -> (mounted, the mount's errno, blocks, block size) of the kernel's
// internal volume, or None in an image without one.
static mp_obj_t mod_kvol(void) {
    if (moy_kvol_state == NULL) {
        return mp_const_none;
    }
    int mounted, err;
    uint32_t blocks, bsize;
    moy_kvol_state(&mounted, &err, &blocks, &bsize);
    mp_obj_t t[4] = {mp_obj_new_bool(mounted), MP_OBJ_NEW_SMALL_INT(err),
                     mp_obj_new_int_from_uint(blocks), mp_obj_new_int_from_uint(bsize)};
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_kvol_obj, mod_kvol);

// kvol_ready() -> the internal volume's blocks that stand erased for the next save.
static mp_obj_t mod_kvol_ready(void) {
    return MP_OBJ_NEW_SMALL_INT(moy_kvol_ready != NULL ? moy_kvol_ready() : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_kvol_ready_obj, mod_kvol_ready);

static const mp_rom_map_elem_t moy_store_globals_table[] = {
    {MP_ROM_QSTR(MP_QSTR_kvol), MP_ROM_PTR(&mod_kvol_obj)},
    {MP_ROM_QSTR(MP_QSTR_kvol_ready), MP_ROM_PTR(&mod_kvol_ready_obj)},
    #if defined(MOY_STORE_KVFS)
    {MP_ROM_QSTR(MP_QSTR_KVfs), MP_ROM_PTR(&moy_kvfs_type)},
    #endif
    #if defined(MOY_STORE_KVOL_RAM)
    {MP_ROM_QSTR(MP_QSTR_kvol_image), MP_ROM_PTR(&mod_kvol_image_obj)},
    {MP_ROM_QSTR(MP_QSTR_kvol_load), MP_ROM_PTR(&mod_kvol_load_obj)},
    {MP_ROM_QSTR(MP_QSTR_kvol_cut), MP_ROM_PTR(&mod_kvol_cut_obj)},
    {MP_ROM_QSTR(MP_QSTR_kvol_ahead), MP_ROM_PTR(&mod_kvol_ahead_obj)},
    {MP_ROM_QSTR(MP_QSTR_kvol_erases), MP_ROM_PTR(&mod_kvol_erases_obj)},
    {MP_ROM_QSTR(MP_QSTR_quiet_ms), MP_ROM_PTR(&mod_quiet_ms_obj)},
    #endif
    #if MICROPY_VFS_FAT
    { MP_ROM_QSTR(MP_QSTR_card), MP_ROM_PTR(&moy_store_card_obj) },
    { MP_ROM_QSTR(MP_QSTR_card_stats), MP_ROM_PTR(&moy_store_card_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_card_hold), MP_ROM_PTR(&moy_store_card_hold_obj) },
    #if defined(MOY_STORE_CARD_RAM)
    { MP_ROM_QSTR(MP_QSTR_card_ram), MP_ROM_PTR(&moy_store_card_ram_obj) },
    #endif
    #endif
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_store) },
    { MP_ROM_QSTR(MP_QSTR_lock_stats), MP_ROM_PTR(&mod_lock_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_pmem_read), MP_ROM_PTR(&mod_pmem_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_pmem_save), MP_ROM_PTR(&mod_pmem_save_obj) },
    { MP_ROM_QSTR(MP_QSTR_pmem_cell), MP_ROM_PTR(&mod_pmem_cell_obj) },
    { MP_ROM_QSTR(MP_QSTR_save_wait), MP_ROM_PTR(&mod_save_wait_obj) },
    #ifdef MOY_SAVE_HUSH_MS
    { MP_ROM_QSTR(MP_QSTR_save_hush), MP_ROM_PTR(&mod_save_hush_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_save_file), MP_ROM_PTR(&mod_save_file_obj) },
    { MP_ROM_QSTR(MP_QSTR_save_step), MP_ROM_PTR(&mod_save_step_obj) },
    { MP_ROM_QSTR(MP_QSTR_save_steps), MP_ROM_PTR(&mod_save_steps_obj) },
    { MP_ROM_QSTR(MP_QSTR_ops), MP_ROM_PTR(&mod_ops_obj) },
    { MP_ROM_QSTR(MP_QSTR_tree_text), MP_ROM_PTR(&mod_tree_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_text_of), MP_ROM_PTR(&mod_text_of_obj) },
    { MP_ROM_QSTR(MP_QSTR_tree_is), MP_ROM_PTR(&mod_tree_is_obj) },
    { MP_ROM_QSTR(MP_QSTR_tree_clone), MP_ROM_PTR(&mod_tree_clone_obj) },
    { MP_ROM_QSTR(MP_QSTR_save_failed), MP_ROM_PTR(&mod_save_failed_obj) },
    { MP_ROM_QSTR(MP_QSTR_save_busy), MP_ROM_PTR(&mod_save_busy_obj) },
    { MP_ROM_QSTR(MP_QSTR_pmem_tidy), MP_ROM_PTR(&mod_pmem_tidy_obj) },
    { MP_ROM_QSTR(MP_QSTR_pmem_settle), MP_ROM_PTR(&mod_pmem_settle_obj) },
    { MP_ROM_QSTR(MP_QSTR_pmem_log), MP_ROM_PTR(&mod_pmem_log_obj) },
    { MP_ROM_QSTR(MP_QSTR_save_stats), MP_ROM_PTR(&mod_save_stats_obj) },
    #if defined(MOY_STORE_TASK)
    { MP_ROM_QSTR(MP_QSTR_task), MP_ROM_PTR(&mod_task_obj) },
    { MP_ROM_QSTR(MP_QSTR_task_join), MP_ROM_PTR(&mod_task_join_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_set_publish_root), MP_ROM_PTR(&mod_set_publish_root_obj) },
    { MP_ROM_QSTR(MP_QSTR_publish), MP_ROM_PTR(&mod_publish_obj) },
    { MP_ROM_QSTR(MP_QSTR_publish_bak), MP_ROM_PTR(&mod_publish_bak_obj) },
    { MP_ROM_QSTR(MP_QSTR_publish_mark), MP_ROM_PTR(&mod_publish_mark_obj) },
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&mod_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_write_bytes), MP_ROM_PTR(&mod_write_bytes_obj) },
    { MP_ROM_QSTR(MP_QSTR_replace), MP_ROM_PTR(&mod_replace_obj) },
    { MP_ROM_QSTR(MP_QSTR_let_go), MP_ROM_PTR(&mod_let_go_obj) },
    { MP_ROM_QSTR(MP_QSTR_read_recover), MP_ROM_PTR(&mod_read_recover_obj) },
    { MP_ROM_QSTR(MP_QSTR_read_strict), MP_ROM_PTR(&mod_read_strict_obj) },
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&mod_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_read_bytes), MP_ROM_PTR(&mod_read_bytes_obj) },
    { MP_ROM_QSTR(MP_QSTR_read_stamped), MP_ROM_PTR(&mod_read_stamped_obj) },
    { MP_ROM_QSTR(MP_QSTR_bak_stamp), MP_ROM_PTR(&mod_bak_stamp_obj) },
    { MP_ROM_QSTR(MP_QSTR_bak_path), MP_ROM_PTR(&mod_bak_path_obj) },
    { MP_ROM_QSTR(MP_QSTR_stamp), MP_ROM_PTR(&mod_stamp_obj) },
    { MP_ROM_QSTR(MP_QSTR_crc_file), MP_ROM_PTR(&mod_crc_file_obj) },
    { MP_ROM_QSTR(MP_QSTR_claim), MP_ROM_PTR(&mod_claim_obj) },
    { MP_ROM_QSTR(MP_QSTR_forget_bak), MP_ROM_PTR(&mod_forget_bak_obj) },
    { MP_ROM_QSTR(MP_QSTR_heal), MP_ROM_PTR(&mod_heal_obj) },
    { MP_ROM_QSTR(MP_QSTR_unmark), MP_ROM_PTR(&mod_unmark_obj) },
    { MP_ROM_QSTR(MP_QSTR_remove), MP_ROM_PTR(&mod_remove_obj) },
    { MP_ROM_QSTR(MP_QSTR_mkdir), MP_ROM_PTR(&mod_mkdir_obj) },
    { MP_ROM_QSTR(MP_QSTR_exists), MP_ROM_PTR(&mod_exists_obj) },
    { MP_ROM_QSTR(MP_QSTR_mem), MP_ROM_PTR(&mod_mem_obj) },
    { MP_ROM_QSTR(MP_QSTR_catalogue), MP_ROM_PTR(&mod_catalogue_obj) },
    { MP_ROM_QSTR(MP_QSTR_entry), MP_ROM_PTR(&mod_entry_obj) },
    { MP_ROM_QSTR(MP_QSTR_load), MP_ROM_PTR(&mod_load_obj) },
    { MP_ROM_QSTR(MP_QSTR_skip), MP_ROM_PTR(&mod_skip_obj) },
    { MP_ROM_QSTR(MP_QSTR_pack), MP_ROM_PTR(&mod_pack_obj) },
    { MP_ROM_QSTR(MP_QSTR_pack_paths), MP_ROM_PTR(&mod_pack_paths_obj) },
    { MP_ROM_QSTR(MP_QSTR_unpack), MP_ROM_PTR(&mod_unpack_obj) },
    { MP_ROM_QSTR(MP_QSTR_adopt), MP_ROM_PTR(&mod_adopt_obj) },
    #ifdef MOY_CONSOLE
    { MP_ROM_QSTR(MP_QSTR_journal_base), MP_ROM_PTR(&mod_journal_base_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_follow), MP_ROM_PTR(&mod_journal_follow_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_gen), MP_ROM_PTR(&mod_journal_gen_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_done), MP_ROM_PTR(&mod_journal_done_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_recover), MP_ROM_PTR(&mod_journal_recover_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_sound), MP_ROM_PTR(&mod_journal_sound_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_append), MP_ROM_PTR(&mod_journal_append_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_walk), MP_ROM_PTR(&mod_journal_walk_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_look), MP_ROM_PTR(&mod_journal_look_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_can), MP_ROM_PTR(&mod_journal_can_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_compact), MP_ROM_PTR(&mod_journal_compact_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_list), MP_ROM_PTR(&mod_journal_list_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_snap), MP_ROM_PTR(&mod_journal_snap_obj) },
    { MP_ROM_QSTR(MP_QSTR_journal_restore), MP_ROM_PTR(&mod_journal_restore_obj) },
    { MP_ROM_QSTR(MP_QSTR_graduate), MP_ROM_PTR(&mod_graduate_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_rmtree), MP_ROM_PTR(&mod_rmtree_obj) },
    { MP_ROM_QSTR(MP_QSTR_shelf_record), MP_ROM_PTR(&mod_shelf_record_obj) },
    { MP_ROM_QSTR(MP_QSTR_shelf_without), MP_ROM_PTR(&mod_shelf_without_obj) },
    { MP_ROM_QSTR(MP_QSTR_shelf_remove), MP_ROM_PTR(&mod_shelf_remove_obj) },
    { MP_ROM_QSTR(MP_QSTR_shelf_take), MP_ROM_PTR(&mod_shelf_take_obj) },
    { MP_ROM_QSTR(MP_QSTR_shelf_written), MP_ROM_PTR(&mod_shelf_written_obj) },
    { MP_ROM_QSTR(MP_QSTR_shelf_find), MP_ROM_PTR(&mod_shelf_find_obj) },
    { MP_ROM_QSTR(MP_QSTR_removed_load), MP_ROM_PTR(&mod_removed_load_obj) },
    { MP_ROM_QSTR(MP_QSTR_removed_note), MP_ROM_PTR(&mod_removed_note_obj) },
    { MP_ROM_QSTR(MP_QSTR_removed_drop), MP_ROM_PTR(&mod_removed_drop_obj) },
    { MP_ROM_QSTR(MP_QSTR_copy_files), MP_ROM_PTR(&mod_copy_files_obj) },
    { MP_ROM_QSTR(MP_QSTR_canon), MP_ROM_PTR(&mod_canon_obj) },
    { MP_ROM_QSTR(MP_QSTR_seed), MP_ROM_PTR(&mod_seed_obj) },
    { MP_ROM_QSTR(MP_QSTR_seed_version), MP_ROM_PTR(&mod_seed_version_obj) },
    { MP_ROM_QSTR(MP_QSTR_seed_room), MP_ROM_PTR(&mod_seed_room_obj) },
    { MP_ROM_QSTR(MP_QSTR_seed_changed), MP_ROM_PTR(&mod_seed_changed_obj) },
    { MP_ROM_QSTR(MP_QSTR_folder), MP_ROM_PTR(&mod_folder_obj) },
    { MP_ROM_QSTR(MP_QSTR_loads), MP_ROM_PTR(&mod_loads_obj) },
};
static MP_DEFINE_CONST_DICT(moy_store_globals, moy_store_globals_table);

const mp_obj_module_t moy_store_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_store_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_store, moy_store_module);
