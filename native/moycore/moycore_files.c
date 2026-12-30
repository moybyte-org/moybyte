// A cart's files (moycore_files.h has the contract).

#include <stdio.h>
#include <string.h>

// libmoy's path rules: beside this file on a VM build, in the host's one
// build folder on the host (runtime/host/lua_binding.py).
#if __has_include("libmoy/moy_cartpath.h")
#include "libmoy/moy_cartpath.h"
#else
#include "moy_cartpath.h"
#endif
#include "moy_cat.h"
#include "moy_codec.h"
#include "moy_files.h"
#include "moy_kmem.h"
#include "moy_vol.h"
#include "moycore_files.h"
#include "moycore_lua.h"

#if __has_include("py/nlr.h")
#include "py/nlr.h"
#define FILES_NLR 1
void moy_store_unwind(void);
#else
#define FILES_NLR 0
#endif

// native/moy_store/moy_pmem.h's, where the build links the store's record.
int moy_pmem_read(const char *path, int32_t cells[256]);
#pragma weak moy_pmem_read

#pragma weak moycore_keep_refuses
#pragma weak moycore_keep_log

typedef struct moycore_files {
    moy_files_t *f;
    char *writable;              // libmoy's form: each entry NUL-ended, then a NUL
    char dir[192];               // the cart's folder: `read`'s only root
    char keep_dir[320];          // where its written files are kept
} moycore_files_t;

enum { OP_OPEN, OP_CLOSE, OP_READ, OP_WRITTEN, OP_WRITE, OP_ERASE, OP_LIST, OP_BEGIN, OP_END, OP_THERE };

typedef struct {
    int op;
    moycore_files_t *s;
    const char *path;            // the path, read's name, or list's prefix
    const uint8_t *data;
    uint32_t offset, index;
    uint8_t *dst;
    uint32_t len;
    int32_t r;                   // the answer; preset to the refusal
} fop_t;

static void fop_body(fop_t *q) {
    moycore_files_t *s = q->s;
    size_t n = q->path ? strlen(q->path) : 0;
    switch (q->op) {
        case OP_OPEN:
            s->f = moy_files_open(s->dir);
            break;
        case OP_CLOSE:
            moy_files_close(s->f);
            s->f = NULL;
            break;
        case OP_READ:
            q->r = moy_files_read(s->f, q->path, q->offset, q->dst, q->len);
            break;
        case OP_WRITTEN:
            q->r = moy_files_read_written(s->f, (const uint8_t *)q->path, n, q->offset,
                                          q->dst, q->len);
            break;
        case OP_WRITE:
            if (moycore_keep_refuses != NULL && moycore_keep_refuses(q->len)) {
                q->r = MOY_FILES_NO_ROOM;
                break;
            }
            q->r = moy_files_write(s->f, (const uint8_t *)q->path, n, q->data, q->len);
            if (q->r == 0 && moycore_keep_log != NULL) moycore_keep_log('p', s->keep_dir, q->path);
            break;
        case OP_BEGIN:
            if (moycore_keep_refuses != NULL && moycore_keep_refuses(q->index)) {
                q->r = MOY_FILES_NO_ROOM;
                break;
            }
            q->r = moy_files_write_begin(s->f, (const uint8_t *)q->path, n, (char *)q->dst, q->len);
            break;
        case OP_END:
            q->r = moy_files_write_end(s->f, (const uint8_t *)q->path, n, (int32_t)q->index);
            if (q->r == 0 && moycore_keep_log != NULL) moycore_keep_log('p', s->keep_dir, q->path);
            break;
        case OP_ERASE:
            q->r = moy_files_erase(s->f, (const uint8_t *)q->path, n);
            if (q->r == 0 && moycore_keep_log != NULL) moycore_keep_log('d', s->keep_dir, q->path);
            break;
        case OP_THERE:
            q->r = moy_files_there(s->f, (const uint8_t *)q->path, n);
            break;
        default:
            q->r = moy_files_name(s->f, (const uint8_t *)q->path, n, q->index, q->dst, q->len);
            break;
    }
}

// One store op, inside the gate; a volume that raised is the op's refusal.
static int32_t fop(fop_t *q) {
    if (q->s == NULL || (q->op != OP_OPEN && q->s->f == NULL)) return q->r;
    int gated = moy_vol_gate_enter(q->s->dir);
#if FILES_NLR
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        fop_body(q);
        nlr_pop();
    } else {
        moy_store_unwind();
        if (q->op == OP_OPEN || q->op == OP_CLOSE) q->s->f = NULL;
    }
#else
    fop_body(q);
#endif
    moy_vol_gate_leave(gated);
    return q->r;
}

static uint32_t h_read(void *user, const char *name, uint32_t offset, uint8_t *dst,
                       uint32_t len) {
    fop_t q = { OP_READ, user, name, NULL, offset, 0, dst, len, 0 };
    int32_t r = fop(&q);
    return r < 0 ? 0u : (uint32_t)r;
}

static int32_t h_written(void *user, const char *path, uint32_t offset, uint8_t *dst,
                         uint32_t len) {
    fop_t q = { OP_WRITTEN, user, path, NULL, offset, 0, dst, len, -1 };
    return fop(&q);
}

static int32_t h_write(void *user, const char *path, const uint8_t *data, uint32_t len) {
    fop_t q = { OP_WRITE, user, path, data, 0, 0, NULL, len, MOY_FILES_FAILED };
    return fop(&q);
}

static int32_t h_erase(void *user, const char *path) {
    fop_t q = { OP_ERASE, user, path, NULL, 0, 0, NULL, 0, -1 };
    return fop(&q);
}

static int32_t h_list(void *user, const char *prefix, uint32_t index, uint8_t *dst,
                      uint32_t len) {
    fop_t q = { OP_LIST, user, prefix, NULL, 0, index, dst, len, -1 };
    return fop(&q);
}

void moycore_files_close(moycore_files_t *s) {
    if (s == NULL) return;
    fop_t q = { OP_CLOSE, s, NULL, NULL, 0, 0, NULL, 0, 0 };
    fop(&q);
    moy_kfree(s->writable);
    moy_kfree(s);
}

moycore_files_t *moycore_files_open(const char *dir, const char *writable, size_t n) {
    size_t dn = strlen(dir);
    moycore_files_t *s = moy_kalloc(sizeof(*s), MOY_LIFE_RUN, MOY_KMEM_PSRAM);
    if (s == NULL || dn >= sizeof(s->dir)) {
        moy_kfree(s);
        return NULL;
    }
    memset(s, 0, sizeof(*s));
    memcpy(s->dir, dir, dn + 1);
    if (writable != NULL && n > 0) {
        // Two NULs end libmoy's list, whatever the joined form ended with.
        if ((s->writable = moy_kalloc(n + 2u, MOY_LIFE_RUN, MOY_KMEM_PSRAM)) == NULL) {
            moy_kfree(s);
            return NULL;
        }
        memcpy(s->writable, writable, n);
        s->writable[n] = 0;
        s->writable[n + 1] = 0;
        // A folder grant rides the list (moy_files.h, A FOLDER GRANT).
        n = moy_files_mounts_take(dir, s->writable, n);
        s->writable[n] = 0;
        s->writable[n + 1] = 0;
    }
    fop_t q = { OP_OPEN, s, NULL, NULL, 0, 0, NULL, 0, 0 };
    fop(&q);
    if (s->f == NULL) {
        moy_kfree(s->writable);
        moy_kfree(s);
        return NULL;
    }
    moy_files_folder(dir, s->keep_dir, sizeof(s->keep_dir));
    return s;
}

// The verbs, held to the rules libmoy's are (moy_lua.c's l_read, l_write,
// l_erase and l_list).
int32_t moycore_files_read(moycore_files_t *s, const char *name, size_t n,
                           uint32_t offset, uint8_t *dst, uint32_t len) {
    if (s == NULL || n > MOY_FILE_NAME_MAX || memchr(name, 0, n) || !moy_path_inside(name))
        return 0;
    if (n <= MOY_FILE_PATH_MAX && moy_path_writable(s->writable, name)) {
        int32_t r = h_written(s, name, offset, dst, len);
        if (r >= 0) return r;
    }
    return (int32_t)h_read(s, name, offset, dst, len);
}

int32_t moycore_files_write(moycore_files_t *s, const char *path, size_t n,
                            const uint8_t *data, uint32_t len) {
    char buf[MOY_FILE_PATH_MAX + 1];
    const char *p = s ? moy_path_written(s->writable, (const uint8_t *)path, n, buf) : NULL;
    if (p == NULL) return MOY_FILE_NOT_WRITABLE;
    if (len > MOY_FILE_WRITE_MAX) return MOY_FILE_NO_ROOM;
    int32_t r = h_write(s, p, data, len);
    return r == 0 || r == MOY_FILE_NO_ROOM ? r : MOY_FILE_FAILED;
}

int32_t moycore_files_write_begin(moycore_files_t *s, const char *path, size_t n,
                                  uint32_t len, char *part, size_t cap) {
    char buf[MOY_FILE_PATH_MAX + 1];
    const char *p = s ? moy_path_written(s->writable, (const uint8_t *)path, n, buf) : NULL;
    if (p == NULL) return MOY_FILE_NOT_WRITABLE;
    if (len > MOY_FILE_WRITE_MAX) return MOY_FILE_NO_ROOM;
    fop_t q = { OP_BEGIN, s, p, NULL, 0, len, (uint8_t *)part, (uint32_t)cap, MOY_FILES_FAILED };
    int32_t r = fop(&q);
    return r == 0 || r == MOY_FILE_NO_ROOM ? r : MOY_FILE_FAILED;
}

int32_t moycore_files_write_bytes(const char *part, const uint8_t *data, uint32_t len) {
    moy_vol_t v;
    const char *rest;
    // A module's write to the internal flash is the VM's, as its opens are.
    if (moy_vol_at(part, &v, &rest) == 0 && v.kind == MOY_VOL_KIND_LFS2) {
        return MOYCORE_FILES_NEEDS_VM;
    }
    int gated = moy_vol_gate_enter(part);
    if (gated < 0) return MOYCORE_FILES_NEEDS_VM;
    int32_t r = moy_files_write_bytes(part, data, len);
    moy_vol_gate_leave(gated);
    return r;
}

int32_t moycore_files_write_end(moycore_files_t *s, const char *path, size_t n,
                                int32_t wrote) {
    char buf[MOY_FILE_PATH_MAX + 1];
    const char *p = s ? moy_path_written(s->writable, (const uint8_t *)path, n, buf) : NULL;
    if (p == NULL) return MOY_FILE_NOT_WRITABLE;
    fop_t q = { OP_END, s, p, NULL, 0, (uint32_t)wrote, NULL, 0, MOY_FILES_FAILED };
    int32_t r = fop(&q);
    return r == 0 || r == MOY_FILE_NO_ROOM ? r : MOY_FILE_FAILED;
}

int32_t moycore_files_erase(moycore_files_t *s, const char *path, size_t n) {
    char buf[MOY_FILE_PATH_MAX + 1];
    const char *p = s ? moy_path_written(s->writable, (const uint8_t *)path, n, buf) : NULL;
    return p != NULL && h_erase(s, p) == 0 ? 0 : -1;
}

int32_t moycore_files_list(moycore_files_t *s, const char *prefix, size_t n,
                           uint32_t index, uint8_t *dst, uint32_t cap) {
    if (s == NULL || n > MOY_FILE_NAME_MAX || memchr(prefix, 0, n)) return -1;
    return h_list(s, prefix, index, dst, cap);
}

int moycore_files_there(moycore_files_t *s, const char *path, size_t n) {
    char buf[MOY_FILE_PATH_MAX + 1];
    const char *p = s ? moy_path_written(s->writable, (const uint8_t *)path, n, buf) : NULL;
    if (p == NULL) return -1;
    fop_t q = { OP_THERE, s, p, NULL, 0, 0, NULL, 0, -1 };
    return fop(&q);
}

static void unbind(moy_console *con, moycore_files_t **slot) {
    moycore_files_t *s = *slot;
    moy_host *h = &con->host;
    h->read = NULL;
    h->writable = NULL;
    h->written = NULL;
    h->write = NULL;
    h->erase = NULL;
    h->list = NULL;
    h->files_user = NULL;
    *slot = NULL;
    moycore_files_close(s);
}

int moycore_files_bind(moy_console *con, moycore_files_t **slot, const char *dir,
                       const char *writable, size_t n) {
    unbind(con, slot);
    if (dir == NULL) return 0;
    moycore_files_t *s = moycore_files_open(dir, writable, n);
    if (s == NULL) return -1;
    moy_host *h = &con->host;
    h->read = h_read;
    h->writable = s->writable;
    h->written = h_written;
    h->write = h_write;
    h->erase = h_erase;
    h->list = h_list;
    h->files_user = s;
    *slot = s;
    return 0;
}

// The file at `path` read whole into the kernel's memory and decoded into
// the sheet, inside the bus gate; a volume that raised is no file.
typedef struct {
    const char *path;
    uint8_t *pix;
    size_t cap;
    int rows;
} sheet_op_t;

static void sheet_body(sheet_op_t *q) {
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f;
    uint32_t n = 0;
    if (moy_vol_at(q->path, &v, &rest) != 0 || moy_vol_open(&v, rest, MOY_VOL_READ, &f) != 0) {
        return;
    }
    char *text = moy_vol_size(f, &n) == 0 ? moy_kalloc(n ? n : 1u, MOY_LIFE_KEPT, MOY_KMEM_PSRAM) : NULL;
    size_t got = 0;
    if (text != NULL && moy_vol_read(f, text, n, &got) == 0) {
        q->rows = moy_sheet_hex(q->pix, q->cap, MOY_SHEET_W, MOY_SHEET_H, text, got, 0);
    }
    moy_kfree(text);
    moy_vol_close(f);
}

int moycore_files_sheet(const char *path, uint8_t *pix, size_t cap) {
    sheet_op_t q = { path, pix, cap, -1 };
    int gated = moy_vol_gate_enter(path);
#if FILES_NLR
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        sheet_body(&q);
        nlr_pop();
    } else {
        moy_store_unwind();
    }
#else
    sheet_body(&q);
#endif
    moy_vol_gate_leave(gated);
    return q.rows;
}

// -- the run's world ------------------------------------------------------------

// The file `dir`/`name` read whole into the kernel's memory, or NULL (no
// file, no memory, a volume that raised); *n its length. Inside the gate.
typedef struct {
    const char *path;
    char *text;
    uint32_t n;
} slurp_op_t;

static void slurp_body(slurp_op_t *q) {
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f;
    if (moy_vol_at(q->path, &v, &rest) != 0 || moy_vol_open(&v, rest, MOY_VOL_READ, &f) != 0) {
        return;
    }
    uint32_t n = 0;
    char *text = moy_vol_size(f, &n) == 0 ? moy_kalloc(n ? n : 1u, MOY_LIFE_KEPT, MOY_KMEM_PSRAM) : NULL;
    size_t got = 0;
    if (text != NULL && moy_vol_read(f, text, n, &got) == 0) {
        q->text = text;
        q->n = (uint32_t)got;
        text = NULL;
    }
    moy_kfree(text);
    moy_vol_close(f);
}

static char *slurp(const char *dir, const char *name, uint32_t *n) {
    char path[288];
    int pn = snprintf(path, sizeof path, "%s/%s", dir, name);
    if (pn <= 0 || (size_t)pn >= sizeof path) return NULL;
    slurp_op_t q = { path, NULL, 0 };
    int gated = moy_vol_gate_enter(path);
#if FILES_NLR
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        slurp_body(&q);
        nlr_pop();
    } else {
        moy_store_unwind();
        moy_kfree(q.text);
        q.text = NULL;
    }
#else
    slurp_body(&q);
#endif
    moy_vol_gate_leave(gated);
    *n = q.n;
    return q.text;
}

static void pmem_body(const char *path, int32_t *cells) {
#if FILES_NLR
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        moy_pmem_read(path, cells);
        nlr_pop();
    } else {
        moy_store_unwind();
        memset(cells, 0, 256 * sizeof(int32_t));
    }
#else
    moy_pmem_read(path, cells);
#endif
}

int moycore_files_flags(const char *dir, uint8_t *flags, size_t cap) {
    uint32_t n = 0;
    char *text = slurp(dir, "flags.moyflags", &n);
    memset(flags, 0, cap);
    if (text == NULL) return 0;
    moy_flags_hex(flags, cap, text, n);
    moy_kfree(text);
    return 1;
}

int moycore_files_world(moycore_run_t *c, const char *dir, int world) {
    if (moy_pmem_read != NULL) {
        char path[288];
        int pn = snprintf(path, sizeof path, "%s/pmem.bin", dir);
        if (pn > 0 && (size_t)pn < sizeof path) {
            int gated = moy_vol_gate_enter(path);
            pmem_body(path, c->pmem);
            moy_vol_gate_leave(gated);
        }
    }
    if (!world) return 0;
    c->world = 1;
    moycore_files_flags(dir, c->flags, sizeof c->flags);
    uint32_t n = 0;
    char *text = slurp(dir, "map.moymap", &n);
    int w = MOYCORE_MAP_W, h = MOYCORE_MAP_H;
    size_t at = text != NULL ? moy_map_head(text, n, &w, &h) : 0;
    int rc = moycore_run_own_map(c, w, h);
    if (rc == 0 && text != NULL && c->map_own != NULL) {
        moy_map_hex(c->map_own, (size_t)w * (size_t)h, w, h, text + at, n - at);
    }
    moy_kfree(text);
    return rc;
}

typedef struct {
    const char *dir;
    int rc;
} scenes_ctx_t;

static int scenes_entry(void *ctx, const moy_cat_entry_t *e) {
    scenes_ctx_t *q = ctx;
    for (size_t i = 0; i < e->scenes_n && q->rc == 0; i++) {
        char name[160], file[192];
        size_t nn = e->scene_n[i];
        if (nn >= sizeof name) continue;
        memcpy(name, e->scenes[i], nn);
        name[nn] = 0;
        int fn = snprintf(file, sizeof file, "scenes/%s.moyscene", name);
        if (fn <= 0 || (size_t)fn >= sizeof file) continue;
        uint32_t n = 0;
        char *text = slurp(q->dir, file, &n);
        if (text != NULL) {
            q->rc = moycore_lua_scene_put(name, text, n);
            moy_kfree(text);
        }
    }
    return 0;
}

int moycore_files_scenes(const char *dir) {
    scenes_ctx_t q = { dir, 0 };
    if (moy_cat_entry(dir, scenes_entry, NULL, &q) != 0) return 0;
    return q.rc;
}

int moycore_lua_files(const char *dir, const char *writable, size_t n) {
    return moycore_files_bind(&moycore_RUN.c.con, &moycore_RUN.files, dir, writable, n);
}
