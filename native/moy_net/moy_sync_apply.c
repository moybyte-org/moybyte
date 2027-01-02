// The sync RPC's receiving half (moy_net.h): one batch's ops applied into a
// store through native/moy_store, one op at a time.
//
// A path is an allowlist of shape: forward slashes only, at most 256
// characters, no empty or dot segment, no backslash, NUL, CR or LF inside one,
// and nothing the wire's skip rule keeps home (moy_store_skip), so a batch can
// never name journal/ or a store backup. A whole file publishes through
// moy_fs's crash-safe write; a chunked one stages in `<path>.tmp` and
// publishes by the rename rotation that leaves the previous file as the
// store's unstamped backup (moy_fs_bak_path). On the
// carts root of a store of record, every text file that lands is a journal
// commit (moy_journal_append), after the file is durable: a journal that
// cannot be written costs a history entry, never the write. On the apps root
// a file is `<id>/<key>` of one app's flat folder and lands as bytes alone
// (moy_net.h's moy_sync_store_t), with no backup left beside it.
// A cart delete (`dc`) of a built-in is the console's own removal: a core
// cart is refused, an optional one's removal recorded before it goes, and
// the first file to land in a cart folder drops the folder's line
// (native/moy_store/moy_removed.h).
// An op on a cart the console has deleted since the page read the store is
// refused MOY_SYNC_GONE (moy_gone.h's THE DELETED), so a page that slept
// writes nothing into the cart that took the name.
// A files delete that names a place in the Trash (`trash`) is the user-files
// layer's own move there, its history with it, and a `restore` its move back
// (native/moy_store/moy_ufiles.h): no byte of the file crosses. Where the
// move cannot be done the op is refused with nothing moved, "name taken"
// and "not there" by those names. An image without the layer (the Zeros)
// has no Trash and refuses both, "no Trash".

#include "moy_cold.h"
#include <stdio.h>
#include <string.h>

#include "moy_sb.h"
#include "moy_codec.h"
#include "moy_files.h"
#include "moy_fs.h"
#include "moy_gone.h"
#include "moy_journal.h"
#include "moy_json.h"
#include "moy_net.h"
#include "moy_removed.h"
#include "moy_ufiles.h"
#include "moy_vol.h"

// What a builder here grows in: the store's call scratch.
static const moy_htab_mem_t STORE_MEM = { moy_store_alloc, moy_store_free };

#define REL_CHARS 256
#define REL_BYTES (REL_CHARS * 2)
#define SEGS (REL_CHARS / 2 + 1)
#define RMTREE_DEPTH 6
#define PATH_CAP (REL_BYTES + 128)

typedef struct {
    const moy_sync_store_t *s;
    int root;
    const char *dir;                // the root's path
    char rel[REL_BYTES + 1];
    size_t rel_n;
    uint16_t seg[SEGS];             // each segment's offset in rel
    uint16_t seg_n[SEGS];
    int nseg;
    char tree[PATH_CAP];            // rmtree's one path, grown and cut in place
    char full[PATH_CAP];            // the op's file
    char a[PATH_CAP], b[PATH_CAP];  // scratch paths: never on the VM's stack
    int fresh;                      // the op landed the first file of a cart folder
    int room;                       // the volume holds the batch's writes (fits)
    moy_gone_t gone;          // the console's list of deleted carts (moy_shelf.h),
    uint32_t gone_seq;              // as of this
    int gone_have;
    int64_t at;                     // the page's number in it, -1: none of it
    uint32_t own_at;                // that number moved on by its own deletions alone, or 0
    uint32_t own;                   // the number of its last deletion, and the cart
    char own_cart[REL_BYTES + 1];
    uint32_t step, step_cart;       // the batch's journal step, and the crc of its cart
} op_t;

static const char *const SHELF[] = {"manifest.json", "sheet.json", "cover.png"};

static const char *last_seg(const op_t *o) {
    return o->rel + o->seg[o->nseg - 1];
}

static int is_shelf(const char *name) {
    for (size_t i = 0; i < sizeof(SHELF) / sizeof(SHELF[0]); i++) {
        if (strcmp(name, SHELF[i]) == 0) {
            return 1;
        }
    }
    return 0;
}

// The user-files layer's trash by path (weak: an image that
// denies moy_app links no such layer).
#pragma weak moy_uf_trash_in
#pragma weak moy_uf_trash_out
#pragma weak moy_uf_trash_drop

// moy_pmem.h's (weak: an image without the pmem record links none).
void moy_pmem_forget(const char *path);
#pragma weak moy_pmem_forget

// An app's prefs file (runtime/carts/moy_docs.py's PREFS_NAME) landed in
// folder `id` (its first segment): the console's store of that app's prefs
// merges it, unless the app's service keeps them, whose store is of record
// (a reboot before the service's next write would start it on the page's).
// moy_net.h declares both; weak: a build with no console's prefs links none.
#define PREFS_NAME "%prefs"
#pragma weak moy_prefs_landed
#pragma weak moy_prefs_service_owns

// `gone`: the file was deleted, every row the page held taken away.
static void prefs_landed(const op_t *o, int gone) {
    if (moy_prefs_landed == NULL || o->root != MOY_SYNC_APPS || o->nseg != 2
        || strcmp(last_seg(o), PREFS_NAME) != 0) {
        return;
    }
    if (gone) {
        moy_prefs_landed(o->rel + o->seg[0], o->seg_n[0], "", 0);
        return;
    }
    moy_buf_t b = { 0 };
    if (moy_fs_read_file(o->full, 256u * 1024u, &b) == 0) {
        moy_prefs_landed(o->rel + o->seg[0], o->seg_n[0], (const char *)b.p, b.n);
    }
    moy_buf_free(&b);
}

// runtime/carts/moy_sync.py's is_binary: a cart's cover by name, a theme
// package's fonts and sheets and a cart's recorded sounds, data and saves and
// image pack by suffix.
static int is_binary(const char *name) {
    static const char *const suffixes[] = {".fnt", ".moygfx", ".pcm", ".bin", ".moypak"};
    size_t n = strlen(name);
    if (strcmp(name, "cover.png") == 0) {
        return 1;
    }
    for (size_t i = 0; i < sizeof(suffixes) / sizeof(suffixes[0]); i++) {
        size_t k = strlen(suffixes[i]);
        if (n > k && strcmp(name + n - k, suffixes[i]) == 0) {
            return 1;
        }
    }
    return 0;
}

// The code points in n bytes of UTF-8, as Python's len(str) counts them.
static size_t chars(const char *s, size_t n) {
    size_t k = 0;
    for (size_t i = 0; i < n; i++) {
        k += ((unsigned char)s[i] & 0xC0) != 0x80;
    }
    return k;
}

// The decoded string value of `key` in the op, or NULL when it has none or it
// is not a string. `*n` its length; the buffer is moy_store_alloc'd.
static char *str_field(const char *op, const char *op_end, const char *key,
                       size_t *n, size_t *cap) {
    const char *v, *ve;
    if (!moy_json_get(op, op_end, key, &v, &ve)
        || moy_json_kind(v, ve) != MOY_JSON_STR) {
        return NULL;
    }
    *cap = moy_json_strlen(v, ve) + 1u;
    char *out = moy_store_alloc(*cap);
    if (out == NULL) {
        return NULL;
    }
    *n = moy_json_str(v, ve, out);
    out[*n] = '\0';
    return out;
}

// The op's string member `key` decoded and NUL-ended, `*n` its length: where
// it lies in the batch when the batch is the caller's to overwrite (`*cap` 0:
// nothing to free), else str_field's block. NULL when the op has none.
static char *text_of(const op_t *o, const char *op, const char *op_end,
                     const char *key, size_t *n, size_t *cap) {
    if (!o->s->spend) {
        return str_field(op, op_end, key, n, cap);
    }
    const char *v, *ve;
    if (!moy_json_get(op, op_end, key, &v, &ve)
        || moy_json_kind(v, ve) != MOY_JSON_STR) {
        return NULL;
    }
    char *out = (char *)v;          // the decode never passes its own reading
    *n = moy_json_str(v, ve, out);
    out[*n] = '\0';
    *cap = 0;
    return out;
}

static void text_free(char *t, size_t cap) {
    if (cap) {
        moy_store_free(t, cap);
    }
}

static int truthy(const char *op, const char *op_end, const char *key) {
    const char *v, *ve;
    return moy_json_get(op, op_end, key, &v, &ve) && moy_json_truthy(v, ve);
}

// Whether `key` is present and not null.
static int has(const char *op, const char *op_end, const char *key,
               const char **v, const char **ve) {
    return moy_json_get(op, op_end, key, v, ve)
           && moy_json_kind(*v, *ve) != MOY_JSON_NULL;
}

// The op's `part`: -1 when there is none (absent or null), 0 for the first
// (a value json.loads makes equal to 0), 1 for any other.
static int part_of(const char *op, const char *op_end) {
    const char *v, *ve;
    if (!has(op, op_end, "part", &v, &ve)) {
        return -1;
    }
    return moy_json_truthy(v, ve) ? 1 : 0;
}

// The path rule (moy_net.h's moy_sync_path), each segment's offset and
// length into seg/seg_n when they are not NULL.
static int split_rel(const char *rel, size_t n, int history, uint16_t *seg,
                     uint16_t *seg_n) {
    if (n == 0 || n > REL_BYTES || chars(rel, n) > REL_CHARS) {
        return 0;
    }
    int nseg = 0;
    size_t a = 0;
    for (size_t i = 0; i <= n; i++) {
        if (i < n && rel[i] != '/') {
            char c = rel[i];
            if (c == '\\' || c == '\0' || c == '\r' || c == '\n') {
                return 0;
            }
            continue;
        }
        size_t k = i - a;
        if (k == 0 || (k == 1 && rel[a] == '.')
            || (k == 2 && rel[a] == '.' && rel[a + 1] == '.')
            || moy_store_skip(rel + a, k, history)) {
            return 0;
        }
        if (seg != NULL) {
            seg[nseg] = (uint16_t)a;
            seg_n[nseg] = (uint16_t)k;
        }
        nseg++;
        a = i + 1;
    }
    return nseg;
}

int moy_sync_path(const char *p, size_t n, int history) {
    return split_rel(p, n, history, NULL, NULL);
}

static int safe_rel(op_t *o, const char *p, size_t n) {
    if (n == 0 || n > REL_BYTES) {
        return 0;
    }
    memcpy(o->rel, p, n);
    o->rel[n] = '\0';
    o->rel_n = n;
    o->nseg = split_rel(o->rel, n, 0, o->seg, o->seg_n);
    return o->nseg > 0;
}

// `<dir>/<the first k segments><suffix>` into out (NUL-terminated), or 0.
static int path_of(const op_t *o, int k, const char *suffix, char *out,
                   size_t cap) {
    size_t end = k >= o->nseg ? o->rel_n
                 : (size_t)(o->seg[k - 1] + o->seg_n[k - 1]);
    int w = snprintf(out, cap, "%s/%.*s%s", o->dir, (int)end, o->rel, suffix);
    return w > 0 && (size_t)w < cap;
}

static void mkdirs(op_t *o) {
    char *path = o->a;
    if (o->root == MOY_SYNC_FILES || o->root == MOY_SYNC_APPS) {
        moy_fs_mkdir(o->dir);
    }
    for (int k = 1; k < o->nseg; k++) {
        if (path_of(o, k, "", path, PATH_CAP)) {
            moy_fs_mkdir(path);
        }
    }
}

// `src` and `suf` into dst (PATH_CAP), or 0 when they do not fit.
static int suffixed(char *dst, const char *src, const char *suf) {
    size_t n = strlen(src), k = strlen(suf);
    if (n + k + 1u > PATH_CAP) {
        return 0;
    }
    memcpy(dst, src, n);
    memcpy(dst + n, suf, k + 1u);
    return 1;
}

// The store's backup of `src` (moy_fs_bak_path) into `dst`, PATH_CAP bytes.
static int bak_of(char *dst, const char *src) {
    size_t n;
    char *b = moy_fs_bak_path(src, &n);
    int ok = b != NULL && n <= PATH_CAP;
    if (ok) {
        memcpy(dst, b, n);
    }
    if (b != NULL) {
        moy_store_free(b, n);
    }
    return ok;
}

static int at(const char *path, moy_vol_t *v, const char **rest) {
    return moy_vol_at(path, v, rest);
}

static int append(const char *path, const void *data, size_t n) {
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f;
    int rc = at(path, &v, &rest);
    if (rc == 0) {
        rc = moy_vol_open(&v, rest, MOY_VOL_APPEND, &f);
    }
    if (rc == 0) {
        rc = moy_vol_write(f, data, n);
        int rc2 = moy_vol_close(f);
        rc = rc ? rc : rc2;
    }
    return rc;
}

static int copy(const char *src, const char *dst) {
    moy_buf_t b;
    int rc = moy_fs_read_file(src, (size_t)-1 / 2, &b);
    if (rc == 0) {
        rc = moy_fs_write(dst, b.p, b.n);
        moy_buf_free(&b);
    }
    return rc;
}

static int rename_to(const char *src, const char *dst) {
    moy_vol_t a, b;
    const char *ra, *rb;
    int rc = at(src, &a, &ra);
    if (rc == 0) {
        rc = at(dst, &b, &rb);
    }
    if (rc == 0 && (a.kind != b.kind || a.fs != b.fs)) {
        rc = MOY_EXDEV;
    }
    return rc ? rc : moy_vol_rename(&a, ra, rb);
}

// `<path>.tmp` published as `path`, the previous file rotated to its backup.
static int publish_tmp(op_t *o) {
    const char *path = o->full;
    char *tmp = o->a, *bak = o->b;
    if (!suffixed(tmp, path, ".tmp") || !bak_of(bak, path)
        || !moy_fs_exists(tmp)) {
        return MOY_ENODEV;          // the caller names it: no staged tmp
    }
    if (moy_fs_exists(path)) {
        moy_fs_remove(bak);
        if (rename_to(path, bak) != 0) {
            copy(path, bak);
        }
    }
    if (rename_to(tmp, path) != 0) {
        int rc = copy(tmp, path);
        if (rc != 0) {
            return rc;
        }
        moy_fs_remove(tmp);
    }
    return 0;
}

// A listing's names into a builder: each NUL-terminated, then its is_dir byte.
static int collect(void *ctx, const char *name, size_t len, int is_dir,
                   uint32_t size) {
    (void)size;
    moy_sb_t *l = ctx;
    moy_sb_put(l, name, len);
    moy_sb_byte(l, '\0');
    moy_sb_byte(l, (char)(is_dir != 0));
    return l->failed;
}

// The tree at o->tree (`n` bytes) removed, bottom up.
static void rmtree(op_t *o, size_t n, int depth) {
    if (depth > RMTREE_DEPTH) {
        return;
    }
    moy_vol_t v;
    const char *rest;
    moy_sb_t l = moy_sb_grown(&STORE_MEM);
    if (at(o->tree, &v, &rest) == 0 && moy_vol_list(&v, rest, collect, &l) == 0
        && !l.failed) {
        for (size_t i = 0; i < l.n;) {
            const char *name = l.p + i;
            size_t len = strlen(name);
            int dir = l.p[i + len + 1u];
            i += len + 2u;
            if (n + 1u + len >= sizeof(o->tree)) {
                continue;
            }
            o->tree[n] = '/';
            memcpy(o->tree + n + 1u, name, len + 1u);
            if (dir) {
                rmtree(o, n + 1u + len, depth + 1);
            } else {
                moy_fs_remove(o->tree);
            }
            o->tree[n] = '\0';
        }
    }
    moy_sb_free(&l);
    moy_fs_remove(o->tree);
}

// The cart folder of an op whose file the journal keeps, in `o->b`, or NULL. A
// cart's picture is text, though it crosses as bytes.
static const char *journaled(op_t *o) {
    if (!o->s->journal || o->root != MOY_SYNC_CARTS
        || (is_binary(last_seg(o)) && strcmp(last_seg(o), "sprites.moygfx") != 0)
        || !path_of(o, 1, "", o->b, PATH_CAP)) {
        return NULL;
    }
    return o->b;
}

// Before a file that is there is published or removed: what it holds, where
// its journal does not stand at that. A file that arrives new gets none: it
// may be one of a whole cart's, which an undo does not take apart.
static void journal_base(op_t *o) {
    const char *cart = moy_fs_exists(o->full) ? journaled(o) : NULL;
    const char *file = o->rel + o->seg[1];
    uint32_t step;
    if (cart != NULL) {
        moy_journal_base(cart, &file, 1, 0, NULL, 0, 0, o->s->ts, &step);
    }
}

// The file just published (`text`, NULL: read it) or removed (`gone`), as the
// journal's commit of it: a batch's files of one cart are one step.
static void journal(op_t *o, const char *text, size_t n, int gone) {
    const char *cart = journaled(o);
    if (cart == NULL) {
        return;
    }
    moy_buf_t b = {0};
    if (text == NULL && !gone) {
        if (moy_fs_read_file(o->full, (size_t)-1 / 2, &b) != 0
            || !moy_utf8_valid(b.p, b.n)) {
            moy_buf_free(&b);
            return;
        }
        text = b.p;
        n = b.n;
    }
    uint32_t key = moy_fs_crc32(0, cart, strlen(cart));
    moy_jstep_t st = { .ts = o->s->ts, .at = -1, .step = key == o->step_cart ? o->step : 0 };
    moy_journal_append(cart, o->rel + o->seg[1], text, n, -1, &st);
    o->step = st.step;
    o->step_cart = key;
    moy_buf_free(&b);
}

static void why(char *out, const char *text) {
    snprintf(out, 40, "%s", text);
}

static void oserr(char *out, int rc) {
    snprintf(out, 40, "OSError: [Errno %d]", rc);
}

static int write_part(op_t *o, int part, const void *data, size_t n,
                      int bytes) {
    char *tmp = o->a;
    if (!suffixed(tmp, o->full, ".tmp")) {
        return MOY_EINVAL;
    }
    int rc = part != 0 ? append(tmp, data, n)
             : bytes ? moy_fs_write_bytes(tmp, data, n) : moy_fs_write(tmp, data, n);
    if (rc != 0) {
        moy_fs_remove(tmp);         // a file cut short at a part is never published
    }
    return rc;
}

static int shelf_dirty(const op_t *o, int new_item) {
    return o->root == MOY_SYNC_CARTS && (new_item || is_shelf(last_seg(o)));
}

static int in_kinds(const char *kinds, const char *seg, size_t n) {
    for (const char *k = kinds; *k; k += strlen(k) + 1u) {
        if (strlen(k) == n && memcmp(k, seg, n) == 0) {
            return 1;
        }
    }
    return 0;
}

// A files op's move into the Trash (`in`: the path its `trash` names) or back
// (from the path its `restore` names): 0, or 1 with the refusal in `out`.
static int trash_op(op_t *o, const char *op, const char *op_end, int in, char *out) {
    size_t n = 0, cap = 0;
    char *at = str_field(op, op_end, in ? "trash" : "restore", &n, &cap);
    int rc = moy_uf_trash_in == NULL ? MOY_ENODEV
             : at == NULL || !moy_sync_path(at, n, 0) ? MOY_UF_BAD
             : in ? moy_uf_trash_in(o->s->carts, o->rel, at)
             : moy_uf_trash_out(o->s->carts, at, o->rel);
    if (at != NULL) {
        moy_store_free(at, cap);
    }
    if (rc == 0) {
        return 0;
    }
    if (rc > 0 && rc != MOY_EEXIST && rc != MOY_ENODEV) {
        oserr(out, rc);
    } else {
        why(out, rc == MOY_EEXIST ? "name taken" : rc == MOY_UF_NONE ? "not there"
                 : rc == MOY_ENODEV ? "no Trash" : "not a Trash path");
    }
    return 1;
}

// The console's list read again, and the page's number in it.
static void gone_read(op_t *o) {
    moy_buf_free(&o->gone.b);
    o->gone_seq = moy_gone_seq();
    o->gone_have = 1;
    o->at = moy_gone_read(o->s->carts, &o->gone) == 0
            ? moy_gone_at(&o->gone, o->s->at, strlen(o->s->at)) : -1;
    if (o->at >= 0 && o->at < (int64_t)o->own_at) {
        o->at = o->own_at;
    }
}

// Whether the op's cart was deleted since the page read the store: a save an
// app wrote (`apps/<id>/..`) goes by its cart's folder, `<id>.moy`.
static int gone_since(op_t *o) {
    if (o->s->at == NULL || (o->root != MOY_SYNC_CARTS && o->root != MOY_SYNC_APPS)) {
        return 0;
    }
    if (!o->gone_have || o->gone_seq != moy_gone_seq()) {
        gone_read(o);
    }
    if (o->at < 0) {
        return 1;
    }
    snprintf(o->a, PATH_CAP, "%.*s%s", (int)o->seg_n[0], o->rel + o->seg[0],
             o->root == MOY_SYNC_APPS ? ".moy" : "");
    return moy_gone_since(&o->gone, strcmp(o->a, o->own_cart) == 0 ? (int64_t)o->own : o->at, o->a);
}

// The page deletes the cart folder `full` itself: what it writes there next is
// its own new cart. Its number moves along where it had read all before.
static void gone_own(op_t *o, const char *full, moy_sync_result_t *res) {
    int next = o->gone_have && o->at >= 0 && (int64_t)o->gone.n == o->at;
    moy_gone_note(full);
    if (o->s->at == NULL) {
        return;
    }
    gone_read(o);
    if (o->at < 0) {
        return;                         // no list any more: the page reads all again
    }
    o->own = o->gone.n;
    memcpy(o->own_cart, o->rel + o->seg[0], o->seg_n[0]);
    o->own_cart[o->seg_n[0]] = '\0';
    if (next && (int64_t)o->own == o->at + 1) {
        o->at = o->own_at = res->at = o->own;
    }
}

// One op: 0 and *shelf, or 1 with the refusal in `out`.
#define SHELF_DIED 2                    // its cart folder was deleted
static int apply_one(op_t *o, const char *op, const char *op_end, int *shelf,
                     char *out, moy_sync_result_t *res) {
    *shelf = 0;
    o->fresh = 0;
    if (moy_json_kind(op, op_end) != MOY_JSON_OBJ) {
        why(out, "not an op");
        return 1;
    }
    size_t pn = 0, pcap = 0;
    char *p = str_field(op, op_end, "p", &pn, &pcap);
    int ok = p != NULL && safe_rel(o, p, pn);
    if (p != NULL) {
        moy_store_free(p, pcap);
    }
    if (!ok) {
        why(out, "bad path");
        return 1;
    }
    if (o->s->held != NULL && o->s->held(o->root, o->rel, o->rel_n)) {
        why(out, "open on the board");
        return 1;
    }
    if (gone_since(o)) {
        why(out, MOY_SYNC_GONE);
        return 1;
    }
    int dc = truthy(op, op_end, "dc");
    if (o->root == MOY_SYNC_FILES) {
        if (o->s->kinds == NULL) {
            why(out, "no files layer");
            return 1;
        }
        const char *tv, *tve;
        if (o->nseg == 3 && truthy(op, op_end, "d") && moy_uf_trash_drop != NULL
            && o->seg_n[0] == sizeof(MOY_UF_TRASH_DIR) - 1u
            && memcmp(o->rel, MOY_UF_TRASH_DIR, o->seg_n[0]) == 0) {
            // one item of the Trash, a file or a folder, for good
            int rc = moy_uf_trash_drop(o->s->carts, o->rel);
            if (rc != 0) {
                why(out, "not a Trash path");
            }
            return rc != 0;
        }
        if (!in_kinds(o->s->kinds, o->rel, o->seg_n[0])) {
            why(out, "not a file kind");
            return 1;
        }
        if (o->nseg < 2) {
            why(out, dc ? "dc wants an item" : "not a file");
            return 1;
        }
        int in = (dc || truthy(op, op_end, "d")) && has(op, op_end, "trash", &tv, &tve);
        if (in || has(op, op_end, "restore", &tv, &tve)) {
            return trash_op(o, op, op_end, in, out);
        }
    }
    if (o->root == MOY_SYNC_APPS) {
        // `<id>/<key>`, one file of one app's flat folder (dc: `<id>`), and
        // never a write's staging name.
        if (o->nseg != (dc ? 1 : 2)) {
            why(out, dc ? "dc wants an app" : "not an app file");
            return 1;
        }
        if (memchr(o->rel, '~', o->rel_n) != NULL) {
            why(out, "a staging name");
            return 1;
        }
    }
    char *full = o->full;
    if (!path_of(o, o->nseg, ".tmp", full, PATH_CAP)
        || !path_of(o, o->nseg, "", full, PATH_CAP)) {
        why(out, "bad path");       // no room for its staging name
        return 1;
    }
    if (dc) {
        if (o->root == MOY_SYNC_CARTS || o->root == MOY_SYNC_APPS ? o->nseg != 1
            : o->nseg < 2) {
            why(out, "bad dc target");
            return 1;
        }
        if (o->root == MOY_SYNC_CARTS) {
            // A built-in goes as the console's own removal does: a core cart
            // stays, an optional one and the browser console add-on are
            // recorded first (moy_removed.h).
            if (moy_removed_core(o->rel)) {
                why(out, "a core cart");
                return 1;
            }
            int rc = moy_removed_note(o->dir, o->rel);
            if (rc != 0 && rc != MOY_FS_NONE) {
                oserr(out, rc);
                return 1;
            }
        }
        memcpy(o->tree, full, strlen(full) + 1u);
        if (o->root == MOY_SYNC_APPS) {
            moy_files_settle(o->tree);
        }
        if (o->root == MOY_SYNC_CARTS) {
            gone_own(o, full, res);
            if (moy_pmem_forget != NULL) {
                moy_pmem_forget(full);  // its logged pmem goes with its folder
            }
        }
        rmtree(o, strlen(full), 0);
        *shelf = o->root == MOY_SYNC_CARTS ? SHELF_DIED : 0;
        return 0;
    }
    if (o->nseg < 2) {
        why(out, "not a store file");
        return 1;
    }
    const char *bx, *bxe;
    if (o->root == MOY_SYNC_APPS && !has(op, op_end, "b", &bx, &bxe)
        && !truthy(op, op_end, "pub") && !truthy(op, op_end, "d")) {
        why(out, "not bytes");          // an app's file crosses as bytes alone
        return 1;
    }
    if (o->root == MOY_SYNC_APPS && moy_prefs_service_owns != NULL
        && strcmp(last_seg(o), PREFS_NAME) == 0
        && moy_prefs_service_owns(o->rel + o->seg[0], o->seg_n[0])) {
        return 0;                       // taken: its rows crossed as 'P'
    }
    int new_item = 0;
    if (o->root == MOY_SYNC_CARTS) {
        path_of(o, 1, "", o->a, PATH_CAP);
        new_item = !moy_fs_exists(o->a);
    }
    const char *last = last_seg(o);
    if (o->root == MOY_SYNC_CARTS && strcmp(last, "pmem.bin") == 0
        && moy_pmem_forget != NULL) {
        moy_pmem_forget(full);          // the file written or deleted is the pmem now
    }
    if (truthy(op, op_end, "d")) {
        journal_base(o);
        moy_fs_remove(full);
        moy_fs_forget_bak(full);        // a save's marker does not outlive its file
        journal(o, NULL, 0, 1);
        prefs_landed(o, 1);
        *shelf = o->root == MOY_SYNC_CARTS && is_shelf(last);
        return 0;
    }
    if (truthy(op, op_end, "pub")) {
        journal_base(o);
        int rc = publish_tmp(o);
        if (rc == MOY_ENODEV) {
            snprintf(out, 40, "OSError: no staged tmp");
            return 1;
        }
        if (rc != 0) {
            oserr(out, rc);
            return 1;
        }
        if (o->root == MOY_SYNC_APPS) {
            // An app's folder holds its keys and nothing else: the rotated
            // previous file would read as a key of its own.
            if (bak_of(o->b, o->full)) {
                moy_fs_remove(o->b);
            }
            prefs_landed(o, 0);
        }
        journal(o, NULL, 0, 0);
        *shelf = shelf_dirty(o, new_item);
        o->fresh = new_item;
        return 0;
    }
    int part = part_of(op, op_end);
    const char *bv, *bve;
    if (has(op, op_end, "b", &bv, &bve)) {
        if (o->root != MOY_SYNC_APPS && !is_binary(last)) {
            why(out, "not a binary file");
            return 1;
        }
        if (moy_json_kind(bv, bve) != MOY_JSON_STR
            || chars(bv, (size_t)(bve - bv)) > MOY_SYNC_PART_MAX * 2u + 2u) {
            why(out, "op too large");
            return 1;
        }
        if (!o->room) {
            oserr(out, MOY_ENOSPC);
            return 1;
        }
        size_t tn, tcap;
        char *t = text_of(o, op, op_end, "b", &tn, &tcap);
        if (t == NULL) {
            oserr(out, MOY_ENOMEM);
            return 1;
        }
        // the bytes where their base64 lies (never past its own reading), or
        // in a block of the store's beside the batch that must stay whole
        size_t rcap = tcap ? tn / 4u * 3u + 3u : 0;
        unsigned char *raw = rcap ? moy_store_alloc(rcap) : (unsigned char *)t;
        long rn = raw == NULL ? -2 : moy_b64_decode(t, tn, raw);
        text_free(t, tcap);
        if (rn < 0) {
            text_free((char *)raw, raw != NULL ? rcap : 0);
            if (rn == -2) {
                oserr(out, MOY_ENOMEM);
            } else {
                why(out, "bad base64");
            }
            return 1;
        }
        mkdirs(o);
        if (part < 0) {
            journal_base(o);
        }
        int rc = part < 0 ? moy_fs_write_bytes(full, raw, (size_t)rn)
                 : write_part(o, part, raw, (size_t)rn, 1);
        text_free((char *)raw, rcap);
        if (rc != 0) {
            oserr(out, rc);
            return 1;
        }
        if (part < 0) {
            prefs_landed(o, 0);
            journal(o, NULL, 0, 0);
        }
        *shelf = part < 0 && shelf_dirty(o, new_item);
        o->fresh = new_item;
        return 0;
    }
    const char *tv, *tve;
    if (!o->room && moy_json_get(op, op_end, "t", &tv, &tve)) {
        oserr(out, MOY_ENOSPC);
        return 1;
    }
    size_t tn = 0, tcap = 0;
    char *t = text_of(o, op, op_end, "t", &tn, &tcap);
    if (t == NULL) {
        why(out, "no text");
        return 1;
    }
    int rc = 0;
    if (chars(t, tn) > MOY_SYNC_PART_MAX * 2u) {
        why(out, "op too large");
        rc = -1;
    } else {
        mkdirs(o);
        if (part < 0) {
            journal_base(o);
            rc = moy_fs_publish(full, t, tn);
            if (rc == 0) {
                journal(o, t, tn, 0);
            }
        } else {
            rc = write_part(o, part, t, tn, 0);
        }
        if (rc != 0) {
            oserr(out, rc);
        }
    }
    text_free(t, tcap);
    if (rc != 0) {
        return 1;
    }
    *shelf = part < 0 && shelf_dirty(o, new_item);
    o->fresh = new_item;
    return 0;
}

// `name` (n bytes) in the list once, where `cap` has room: 1 when it is there.
static int shelf_put(char *list, size_t cap, const char *name, size_t n) {
    char *p = list;
    while (*p) {
        size_t k = strlen(p);
        if (k == n && memcmp(p, name, n) == 0) {
            return 1;
        }
        p += k + 1u;
    }
    if ((size_t)(p - list) + n + 2u > cap) {
        return 0;
    }
    memmove(p, name, n);
    p[n] = '\0';
    p[n + 1u] = '\0';
    return 1;
}

void moy_sync_shelf_note(char *list, size_t cap, const char *name, size_t n) {
    size_t room = name[0] == '/' ? cap : cap - sizeof("/\0//");  // the two marks always fit
    if (shelf_put(list, room, name, n)) {
        return;
    }
    shelf_put(list, cap, "/", 1);
    if (name[n - 1u] != '/') {
        return;
    }
    char *to = list;                    // the deleted ones and the marks stay
    for (char *p = list; *p;) {
        size_t k = strlen(p) + 1u;
        if (p[k - 2u] == '/') {
            memmove(to, p, k);
            to += k;
        }
        p += k;
    }
    *to = '\0';
    if (!shelf_put(list, room, name, n)) {
        shelf_put(list, cap, "//", 2);
    }
}

// A cart folder the op began: an optional built-in's or the browser console's
// removal record dropped, as an install drops it (moy_removed.h).
static void landed(op_t *o) {
    size_t n = o->seg_n[0];
    memcpy(o->a, o->rel + o->seg[0], n);
    o->a[n] = '\0';
    if (moy_removed_recorded(o->a)) {
        moy_removed_drop(o->dir, o->a);
    }
}

// Whether the volume under `dir` holds what the batch writes: each text twice
// (its backup, then the file) and a block of slack per file, a block being
// the most a small file wastes, with MOY_SYNC_ROOM_KEEP left over. A volume
// that does not count its free bytes (moy_vol_room) holds everything, and
// its own refusal, should one come, is the op's.
#define ROOM_BLOCK 4096u
static int fits(const char *dir, const char *ops, const char *ops_end) {
    moy_json_iter_t it;
    moy_json_iter(&it, ops, ops_end);
    const char *k, *ke, *v, *ve, *t, *te;
    uint64_t need = 0;
    while (moy_json_next(&it, &k, &ke, &v, &ve)) {
        if (moy_json_kind(v, ve) != MOY_JSON_OBJ) {
            continue;
        }
        if (has(v, ve, "b", &t, &te) || has(v, ve, "t", &t, &te)) {
            need += 2u * ((uint64_t)(te - t) + ROOM_BLOCK);
        }
    }
    moy_vol_t vol;
    const char *rest;
    uint64_t room;
    if (need == 0 || at(dir, &vol, &rest) != 0 || moy_vol_room(&vol, rest, &room) != 0) {
        return 1;
    }
    return room >= need + MOY_SYNC_ROOM_KEEP;
}

void moy_sync_apply(const moy_sync_store_t *s, int root, const char *ops,
                    const char *ops_end, moy_sync_result_t *res) {
    memset(res, 0, sizeof(*res));
    op_t *o = moy_store_alloc(sizeof(op_t));   // zeroed; never the VM's stack
    if (o == NULL) {
        return;
    }
    o->s = s;
    o->root = root;
    o->dir = root == MOY_SYNC_FILES ? s->files
             : root == MOY_SYNC_CARTS ? s->carts
             : root == MOY_SYNC_APPS ? s->apps : NULL;
    o->room = o->dir == NULL || fits(o->dir, ops, ops_end);
    moy_json_iter_t it;
    moy_json_iter(&it, ops, ops_end);
    const char *k, *ke, *v, *ve;
    uint32_t i = 0;
    char out[40];
    while (moy_json_next(&it, &k, &ke, &v, &ve)) {
        int shelf = 0;
        int bad = o->dir == NULL ? (why(out, "no such store"), 1)
                  : apply_one(o, v, ve, &shelf, out, res);
        if (bad) {
            if (res->nerr < MOY_SYNC_ERRS) {
                res->err[res->nerr].index = i;
                memcpy(res->err[res->nerr].why, out, sizeof(out));
                res->nerr++;
            }
            res->refused++;
        } else {
            res->applied++;
            if (o->fresh) {
                landed(o);
            }
            if (shelf) {
                res->shelf = 1;
                if (s->shelf != NULL) {
                    size_t n = o->seg_n[0];
                    memcpy(o->a, o->rel + o->seg[0], n);
                    o->a[n] = '/';
                    moy_sync_shelf_note(s->shelf, s->shelf_cap, o->a, n + (shelf == SHELF_DIED));
                }
            }
        }
        i++;
    }
    moy_buf_free(&o->gone.b);
    moy_store_free(o, sizeof(op_t));
}
