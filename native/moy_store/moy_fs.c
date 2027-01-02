// The store's crash-safe write (moy_fs.h has the contract; runtime/carts/moy_fs.py's
// header has the story every branch below follows).

#include "moy_cold.h"
#include <stdio.h>
#include <string.h>
#include <strings.h>

#include "moy_fs.h"

#define STAMP "#moyfs1 "
#define STAMP_LEN 8u
#define PUBLISH "/.publish"
#define HEAD_MAX 1100u      // the longest marker or stamp line read

// A save the marker names: none while `len` is 0.
typedef struct {
    char *path;             // kept, `cap` bytes, NUL-ended
    size_t len, cap;
    uint32_t chars, crc;
    uint8_t whole;          // the file is known to hold it, or nothing can finish it
    uint8_t busy;           // it is being written (the saver lets the lock go between two pieces)
} mark_t;

typedef struct {
    char *root;             // keep-allocated, len + 1
    size_t len;
    uint8_t read;           // the marker was read since the boot
    mark_t m[2];            // its lines: the last save, and an earlier one still owed
} root_t;

static root_t *roots;       // MOY_FS_ROOTS entries, longest root first
static int nroots;

// -- small things --------------------------------------------------------------

static const uint32_t crc_nib[16] = {
    0x00000000u, 0x1db71064u, 0x3b6e20c8u, 0x26d930acu, 0x76dc4190u,
    0x6b6b51f4u, 0x4db26158u, 0x5005713cu, 0xedb88320u, 0xf00f9344u,
    0xd6d6a3e8u, 0xcb61b38cu, 0x9b64c2b0u, 0x86d3d2d4u, 0xa00ae278u,
    0xbdbdf21cu,
};

uint32_t moy_fs_crc32(uint32_t crc, const void *p, size_t n) {
    const uint8_t *b = p;
    crc = ~crc;
    while (n--) {
        crc ^= *b++;
        crc = (crc >> 4) ^ crc_nib[crc & 15u];
        crc = (crc >> 4) ^ crc_nib[crc & 15u];
    }
    return ~crc;
}

void moy_fs_stamp(const char *data, size_t n, uint32_t *chars, uint32_t *crc) {
    uint32_t c = 0;
    for (size_t i = 0; i < n; i++) {
        c += ((uint8_t)data[i] & 0xc0u) != 0x80u;
    }
    *chars = c;
    *crc = moy_fs_crc32(0, data, n);
}

static int fits(const char *p, size_t n, uint32_t chars, uint32_t crc) {
    uint32_t c, k;
    moy_fs_stamp(p, n, &c, &k);
    return c == chars && k == crc;
}

// A stamp taken a piece at a time: the bytes, the code points, the crc32.
typedef struct {
    size_t n;
    uint32_t chars, crc;
} sum_t;

static void sum_add(sum_t *s, const char *p, size_t n) {
    for (size_t i = 0; i < n; i++) {
        s->chars += ((uint8_t)p[i] & 0xc0u) != 0x80u;
    }
    s->crc = moy_fs_crc32(s->crc, p, n);
    s->n += n;
}

void moy_buf_free(moy_buf_t *b) {
    if (b->p != NULL) {
        moy_store_free(b->p, b->n + 1u);
    }
    b->p = NULL;
    b->n = 0;
}

// `a` and `b` joined, scratch: NULL when there is no memory.
static char *join(const char *a, size_t an, const char *b, size_t *out_n) {
    size_t bn = strlen(b), n = an + bn + 1u;
    char *s = moy_store_alloc(n);
    if (s != NULL) {
        memcpy(s, a, an);
        memcpy(s + an, b, bn);
        *out_n = n;
    }
    return s;
}

// A decimal number that fits 32 bits, the whole of [p, p + n).
static int number(const char *p, size_t n, uint32_t *out) {
    uint64_t v = 0;
    if (n == 0 || n > 10) {
        return 0;
    }
    for (size_t i = 0; i < n; i++) {
        if (p[i] < '0' || p[i] > '9') {
            return 0;
        }
        v = v * 10u + (uint64_t)(p[i] - '0');
    }
    if (v > 0xffffffffu) {
        return 0;
    }
    *out = (uint32_t)v;
    return 1;
}

// "#moyfs1 <chars> <crc>\n" -- `line` is `n` bytes, the newline included.
static int parse_stamp(const char *line, size_t n, uint32_t *chars,
                       uint32_t *crc) {
    if (n < STAMP_LEN + 1u || memcmp(line, STAMP, STAMP_LEN) != 0
        || line[n - 1u] != '\n') {
        return 0;
    }
    const char *p = line + STAMP_LEN, *end = line + n - 1u;
    const char *sp = memchr(p, ' ', (size_t)(end - p));
    if (sp == NULL || memchr(sp + 1, ' ', (size_t)(end - sp - 1)) != NULL) {
        return 0;
    }
    return number(p, (size_t)(sp - p), chars)
           && number(sp + 1, (size_t)(end - sp - 1), crc);
}

// "#moyfs1 <chars> <crc> <path>\n": the path is the rest, never empty.
static int parse_mark(const char *line, size_t n, uint32_t *chars,
                      uint32_t *crc, const char **path, size_t *plen) {
    if (n < STAMP_LEN + 1u || memcmp(line, STAMP, STAMP_LEN) != 0
        || line[n - 1u] != '\n') {
        return 0;
    }
    const char *p = line + STAMP_LEN, *end = line + n - 1u;
    const char *s1 = memchr(p, ' ', (size_t)(end - p));
    if (s1 == NULL) {
        return 0;
    }
    const char *s2 = memchr(s1 + 1, ' ', (size_t)(end - s1 - 1));
    if (s2 == NULL || s2 + 1 == end) {
        return 0;
    }
    if (!number(p, (size_t)(s1 - p), chars)
        || !number(s1 + 1, (size_t)(s2 - s1 - 1), crc)) {
        return 0;
    }
    *path = s2 + 1;
    *plen = (size_t)(end - s2 - 1);
    return 1;
}

static int resolve(const char *path, moy_vol_t *v, const char **rest) {
    return moy_vol_at(path, v, rest);
}

// -- the plain verbs --------------------------------------------------------------

int moy_fs_read_file(const char *path, size_t cap, moy_buf_t *out) {
    moy_vol_t v;
    const char *rest;
    out->p = NULL;
    out->n = 0;
    int rc = resolve(path, &v, &rest);
    return rc ? rc : moy_fs_read_vol(&v, rest, cap, out);
}

int moy_fs_crc32_file(const char *path, uint32_t *crc, uint32_t *n) {
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f;
    int rc = resolve(path, &v, &rest);
    if (rc == 0) {
        rc = moy_vol_open(&v, rest, MOY_VOL_READ, &f);
    }
    if (rc != 0) {
        return rc;
    }
    uint8_t buf[256];
    uint32_t c = *crc, total = 0;
    size_t got = 0;
    while ((rc = moy_vol_read(f, buf, sizeof buf, &got)) == 0 && got > 0) {
        c = moy_fs_crc32(c, buf, got);
        total += (uint32_t)got;
    }
    int rc2 = moy_vol_close(f);
    if (rc == 0) {
        rc = rc2;
    }
    if (rc == 0) {
        *crc = c;
        *n = total;
    }
    return rc;
}

int moy_fs_read_vol(const moy_vol_t *v, const char *rest, size_t cap,
                    moy_buf_t *out) {
    moy_vol_file_t *f;
    out->p = NULL;
    out->n = 0;
    int rc = moy_vol_open(v, rest, MOY_VOL_READ, &f);
    if (rc != 0) {
        return rc;
    }
    uint32_t size = 0;
    rc = moy_vol_size(f, &size);
    if (rc == 0 && size > cap) {
        rc = MOY_EFBIG;
    }
    size_t want = size, have = 0;
    char *buf = NULL;
    while (rc == 0) {
        char probe = 0;
        if (buf != NULL && have == want) {
            size_t got = 0;         // as long as it said, unless it grew since
            rc = moy_vol_read(f, &probe, 1, &got);
            if (rc != 0 || got == 0) {
                break;
            }
            if (want >= cap) {
                rc = MOY_EFBIG;
                break;
            }
        }
        if (buf == NULL || have == want) {
            size_t grow = buf == NULL ? want : want + 4096u;
            if (buf != NULL && grow < want + 1u) {
                grow = want + 1u;
            }
            if (grow > cap) {
                grow = cap;
            }
            char *nb = moy_store_alloc(grow + 1u);
            if (nb == NULL) {
                rc = MOY_ENOMEM;
                break;
            }
            if (buf != NULL) {
                memcpy(nb, buf, have);
                moy_store_free(buf, want + 1u);
                nb[have++] = probe;
            }
            buf = nb;
            want = grow;
            if (have == want) {
                continue;
            }
        }
        size_t got = 0;
        rc = moy_vol_read(f, buf + have, want - have, &got);
        if (rc != 0 || got == 0) {
            break;
        }
        have += got;
    }
    int crc_ = moy_vol_close(f);
    if (rc == 0) {
        rc = crc_;
    }
    if (rc != 0) {
        if (buf != NULL) {
            moy_store_free(buf, want + 1u);
        }
        return rc;
    }
    if (buf == NULL) {
        buf = moy_store_alloc(1);
        want = 0;
        if (buf == NULL) {
            return MOY_ENOMEM;
        }
    }
    if (have != want) {             // shrink to what was read, so free sizes agree
        char *nb = moy_store_alloc(have + 1u);
        if (nb == NULL) {
            moy_store_free(buf, want + 1u);
            return MOY_ENOMEM;
        }
        memcpy(nb, buf, have);
        moy_store_free(buf, want + 1u);
        buf = nb;
    }
    buf[have] = 0;
    out->p = buf;
    out->n = have;
    return 0;
}

// The file's first line, newline included, or all of a file with none; at
// most HEAD_MAX bytes into `line`.
static int read_head(const char *path, char *line, size_t *n) {
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f;
    *n = 0;
    int rc = resolve(path, &v, &rest);
    if (rc == 0) {
        rc = moy_vol_open(&v, rest, MOY_VOL_READ, &f);
    }
    if (rc != 0) {
        return rc;
    }
    size_t have = 0;
    while (have < HEAD_MAX) {
        size_t got = 0;
        rc = moy_vol_read(f, line + have, HEAD_MAX - have, &got);
        if (rc != 0 || got == 0) {
            break;
        }
        const char *nl = memchr(line + have, '\n', got);
        have += got;
        if (nl != NULL) {
            have = (size_t)(nl - line) + 1u;
            break;
        }
    }
    moy_vol_close(f);
    *n = have;
    return rc;
}

// One buffer as a source (moy_fs_publish_from's): of one piece, but for the
// saver of FLAT_PIECE ones, the store's lock let go between two.
#define FLAT_PIECE 4096u
typedef struct {
    moy_fs_src_t s;
    const char *p;
    size_t n, at;
} flat_t;

static size_t flat_next(moy_fs_src_t *s, const char **p) {
    flat_t *f = (flat_t *)s;
    size_t left = f->n - f->at;
    if (moy_store_is_saver() && left != 0) {
        if (f->at != 0) {
            moy_store_yield();
        }
        left = left < FLAT_PIECE ? left : FLAT_PIECE;
    }
    *p = f->p + f->at;
    f->at += left;
    return left;
}

static void flat_rewind(moy_fs_src_t *s) {
    ((flat_t *)s)->at = 0;
}

static flat_t flat(const void *data, size_t n) {
    flat_t f = { { flat_next, flat_rewind }, data, n, 0 };
    return f;
}

// `head` (hn bytes) and then the source's pieces, as the file at `path`.
static int write_src(const char *path, const char *head, size_t hn, moy_fs_src_t *src) {
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f;
    int rc = resolve(path, &v, &rest);
    if (rc == 0) {
        rc = moy_vol_open(&v, rest, MOY_VOL_WRITE, &f);
    }
    if (rc != 0) {
        return rc;
    }
    if (hn) {
        rc = moy_vol_write(f, head, hn);
    }
    src->rewind(src);
    const char *p;
    size_t n;
    while (rc == 0 && (n = src->next(src, &p)) != 0) {
        rc = moy_vol_write(f, p, n);
    }
    int crc_ = moy_vol_close(f);
    return rc ? rc : crc_;
}

int moy_fs_write(const char *path, const void *data, size_t n) {
    flat_t f = flat(data, n);
    return write_src(path, NULL, 0, &f.s);
}

int moy_fs_exists(const char *path) {
    moy_vol_t v;
    const char *rest;
    moy_vol_stat_t st;
    return resolve(path, &v, &rest) == 0 && moy_vol_stat(&v, rest, &st) == 0;
}

int moy_fs_stat(const char *path, moy_vol_stat_t *st) {
    moy_vol_t v;
    const char *rest;
    int rc = resolve(path, &v, &rest);
    return rc ? rc : moy_vol_stat(&v, rest, st);
}

int moy_fs_mkdir(const char *path) {
    moy_vol_t v;
    const char *rest;
    int rc = resolve(path, &v, &rest);
    return rc ? rc : moy_vol_mkdir(&v, rest);
}

int moy_fs_remove(const char *path) {
    moy_vol_t v;
    const char *rest;
    int rc = resolve(path, &v, &rest);
    return rc ? rc : moy_vol_remove(&v, rest);
}

// src and dst on one volume, or EXDEV.
static int rename2(const char *src, const char *dst, int replace) {
    moy_vol_t a, b;
    const char *ra, *rb;
    int rc = resolve(src, &a, &ra);
    if (rc == 0) {
        rc = resolve(dst, &b, &rb);
    }
    if (rc != 0) {
        return rc;
    }
    if (a.kind != b.kind || a.fs != b.fs) {
        return MOY_EXDEV;
    }
    return replace ? moy_vol_replace(&a, ra, rb) : moy_vol_rename(&a, ra, rb);
}

// `name` away where it is a second name of `keep`'s bytes (moy_vol_untwin).
void moy_fs_untwin(const char *keep, const char *name) {
    moy_vol_t a, b;
    const char *ra, *rb;
    if (resolve(keep, &a, &ra) == 0 && resolve(name, &b, &rb) == 0 && a.fs == b.fs) {
        moy_vol_untwin(&a, ra, rb);
    }
}

int moy_fs_rename(const char *src, const char *dst) {
    return rename2(src, dst, 0);
}

// `tmp` over `path` in one step.
static int replace(const char *tmp, const char *path) {
    int rc = rename2(tmp, path, 1);
    if (rc != 0) {
        moy_vol_t v, w;
        const char *rt, *rp;
        if (resolve(tmp, &v, &rt) == 0 && resolve(path, &w, &rp) == 0) {
            moy_vol_give_up(&v, rt, rp);
        }
    }
    return rc;
}

int moy_fs_replace(const char *tmp, const char *path) {
    moy_fs_forget_bak(path);            // of the text this one takes the place of
    return replace(tmp, path);
}

int moy_fs_write_bytes(const char *path, const void *data, size_t n) {
    size_t tn;
    char *tmp = join(path, strlen(path), ".tmp", &tn);
    if (tmp == NULL) {
        return MOY_ENOMEM;
    }
    moy_fs_untwin(path, tmp);
    int rc = moy_fs_write(tmp, data, n);
    if (rc != 0) {
        moy_fs_remove(tmp);         // no staging file outlives a refused write
    } else {
        rc = replace(tmp, path);
    }
    moy_store_free(tmp, tn);
    return rc;
}

// -- the marker -----------------------------------------------------------------

// The path of the last save lives in one block made with its root and grown
// only for a longer path: made again at every save, it was a small block that
// lasts, made while a batch's buffer was live.
#define MARK_PATH_KEEP 160u

static void free_marks(root_t *r) {
    for (int i = 0; i < 2; i++) {
        if (r->m[i].path != NULL) {
            moy_store_free(r->m[i].path, r->m[i].cap);
        }
    }
    memset(r->m, 0, sizeof r->m);
}

static void set_mark(mark_t *m, const char *path, size_t plen, uint32_t chars, uint32_t crc) {
    m->len = 0;
    m->whole = m->busy = 0;
    if (plen + 1u > m->cap) {
        if (m->path != NULL) {
            moy_store_free(m->path, m->cap);
        }
        m->cap = plen + 1u > MARK_PATH_KEEP ? plen + 1u : MARK_PATH_KEEP;
        m->path = moy_store_keep(m->cap);
        if (m->path == NULL) {
            m->cap = 0;
            return;
        }
    }
    memcpy(m->path, path, plen);
    m->path[plen] = 0;
    m->len = plen;
    m->chars = chars;
    m->crc = crc;
}

static int names(const mark_t *m, const char *path) {
    return m->len != 0 && strcmp(m->path, path) == 0;
}

static void load_mark(root_t *r);

int moy_fs_root(const char *root) {
    size_t len = strlen(root);
    while (len && root[len - 1u] == '/') {
        len--;
    }
    if (len == 0) {
        return 0;
    }
    if (roots == NULL) {
        roots = moy_store_keep(MOY_FS_ROOTS * sizeof(root_t));
        if (roots == NULL) {
            return MOY_ENOMEM;
        }
    }
    root_t r;
    int at = -1;
    for (int i = 0; i < nroots; i++) {
        if (roots[i].len == len && memcmp(roots[i].root, root, len) == 0) {
            at = i;
            break;
        }
    }
    if (at >= 0) {
        r = roots[at];
        memmove(&roots[at], &roots[at + 1], (size_t)(nroots - at - 1) * sizeof(root_t));
        nroots--;
    } else {
        memset(&r, 0, sizeof r);
        r.root = moy_store_keep(len + 1u);
        if (r.root == NULL) {
            return MOY_ENOMEM;
        }
        memcpy(r.root, root, len);
        r.len = len;
        r.m[0].path = moy_store_keep(MARK_PATH_KEEP);   // with the root; a save makes none
        r.m[0].cap = r.m[0].path != NULL ? MARK_PATH_KEEP : 0;
    }
    // The newest goes first, then a stable sort by length, longest first: an
    // insertion at the first root no longer than it.
    int k = 0;
    while (k < nroots && roots[k].len > len) {
        k++;
    }
    if (nroots == MOY_FS_ROOTS) {           // the shortest falls off
        root_t *last = &roots[nroots - 1];
        if (k == nroots) {
            free_marks(&r);
            moy_store_free(r.root, r.len + 1u);
            return 0;
        }
        free_marks(last);
        moy_store_free(last->root, last->len + 1u);
        nroots--;
    }
    memmove(&roots[k + 1], &roots[k], (size_t)(nroots - k) * sizeof(root_t));
    roots[k] = r;
    nroots++;
    load_mark(&roots[k]);
    return 0;
}

void moy_fs_roots_clear(void) {
    for (int i = 0; i < nroots; i++) {
        free_marks(&roots[i]);
        moy_store_free(roots[i].root, roots[i].len + 1u);
    }
    nroots = 0;
    if (roots != NULL) {
        moy_store_free(roots, MOY_FS_ROOTS * sizeof(root_t));
        roots = NULL;
    }
}

static root_t *root_for(const char *path) {
    size_t n = strlen(path);
    for (int i = 0; i < nroots; i++) {
        root_t *r = &roots[i];
        if (n > r->len && path[r->len] == '/' && memcmp(path, r->root, r->len) == 0) {
            return r;
        }
    }
    return NULL;
}

// The mark `path` has under its root, or NULL.
static mark_t *mark_of(const char *path) {
    root_t *r = root_for(path);
    for (int i = 0; r != NULL && i < 2; i++) {
        if (names(&r->m[i], path)) {
            return &r->m[i];
        }
    }
    return NULL;
}

void moy_fs_unmark(const char *path) {
    mark_t *m = mark_of(path);
    if (m != NULL) {
        m->len = 0;
    }
}

// The store writes the save `path` has a mark for itself, or has ended
// (moy_fs_foreign).
static void set_busy(const char *path, int busy) {
    mark_t *m = mark_of(path);
    if (m != NULL) {
        m->busy = busy != 0;
    }
}

static void set_whole(const char *path, int whole) {
    mark_t *m = mark_of(path);
    if (m != NULL) {
        m->whole = whole != 0;
    }
}

// -- the backup's name -------------------------------------------------------------

size_t moy_fs_bak_into(const char *path, char *out, size_t cap) {
    const char *slash = strrchr(path, '/');
    size_t dn = slash != NULL ? (size_t)(slash - path) + 1u : 0u, pn = strlen(path);
    size_t en = sizeof(MOY_FS_BAK_EXT) - 1u, bn = pn + 1u + en + 1u;
    if (bn <= cap) {
        memcpy(out, path, dn);
        out[dn] = '.';
        memcpy(out + dn + 1u, path + dn, pn - dn);
        memcpy(out + pn + 1u, MOY_FS_BAK_EXT, en + 1u);
    }
    return bn;
}

char *moy_fs_bak_path(const char *path, size_t *n) {
    size_t bn = moy_fs_bak_into(path, NULL, 0);
    char *s = moy_store_alloc(bn);
    if (s != NULL) {
        moy_fs_bak_into(path, s, bn);
        *n = bn;
    }
    return s;
}

int moy_fs_bak_name(const char *name, size_t n) {
    size_t en = sizeof(MOY_FS_BAK_EXT) - 1u;
    return n > en + 1u && name[0] == '.' && memcmp(name + n - en, MOY_FS_BAK_EXT, en) == 0;
}

int moy_fs_bak_stamp(const char *path, uint32_t *chars, uint32_t *crc) {
    size_t bn, n;
    char *bak = moy_fs_bak_path(path, &bn);
    char *line = moy_store_alloc(HEAD_MAX);
    int ok = 0;
    if (bak != NULL && line != NULL && read_head(bak, line, &n) == 0) {
        ok = parse_stamp(line, n, chars, crc);
    }
    if (line != NULL) {
        moy_store_free(line, HEAD_MAX);
    }
    if (bak != NULL) {
        moy_store_free(bak, bn);
    }
    return ok;
}

// What the published `path` should look like: 1 and its stamp, or 0.
static int stamp_for(const char *path, uint32_t *chars, uint32_t *crc) {
    root_t *r = root_for(path);
    if (r == NULL) {
        return moy_fs_bak_stamp(path, chars, crc);
    }
    load_mark(r);
    const mark_t *m = mark_of(path);
    if (m == NULL) {
        return 0;
    }
    *chars = m->chars;
    *crc = m->crc;
    return 1;
}

// -- the crash-safe write and its readers ---------------------------------------------

// The text of the stamped file at `path`: whole, and with `want`'s stamp
// (NULL: with its own). MOY_FS_NONE otherwise, a file with no whole stamp line
// among them.
static int take_bak(const char *path, const uint32_t *want, moy_buf_t *out) {
    moy_buf_t b;
    if (moy_fs_read_file(path, (size_t)-1, &b) != 0) {
        return MOY_FS_NONE;
    }
    const char *nl = memchr(b.p, '\n', b.n);
    size_t hn = nl ? (size_t)(nl - b.p) + 1u : b.n;
    uint32_t chars, crc;
    if (!parse_stamp(b.p, hn, &chars, &crc)
        || (want != NULL && (chars != want[0] || crc != want[1]))
        || !fits(b.p + hn, b.n - hn, chars, crc)) {
        moy_buf_free(&b);
        return MOY_FS_NONE;         // another save's, or torn: refused, never published
    }
    moy_buf_t r = { moy_store_alloc(b.n - hn + 1u), b.n - hn };
    if (r.p == NULL) {
        moy_buf_free(&b);
        return MOY_ENOMEM;
    }
    memcpy(r.p, b.p + hn, r.n);
    moy_buf_free(&b);
    *out = r;
    return 0;
}

int moy_fs_read_stamped(const char *path, moy_buf_t *out) {
    return take_bak(path, NULL, out);
}

// The save a read of `path` expects (stamp_for), from its backup.
static int read_bak(const char *path, moy_buf_t *out) {
    uint32_t want[2];
    size_t bn;
    if (!stamp_for(path, &want[0], &want[1])) {
        return MOY_FS_NONE;
    }
    char *bak = moy_fs_bak_path(path, &bn);
    if (bak == NULL) {
        return MOY_ENOMEM;
    }
    int rc = take_bak(bak, want, out);
    moy_store_free(bak, bn);
    return rc;
}

void moy_fs_forget_bak(const char *path) {
    size_t bn;
    char *bak = moy_fs_bak_path(path, &bn);
    if (bak != NULL) {
        moy_fs_remove(bak);
        moy_store_free(bak, bn);
    }
}

static int finish(mark_t *m);

// `m`'s save made whole, and then no save to come back to. One the memory or
// the medium refuses stays: its backup is the only copy, and what was to take
// its place may be refused too.
static void let_go(mark_t *m) {
    if (finish(m)) {
        m->len = 0;
        moy_fs_forget_bak(m->path);
    }
}

void moy_fs_foreign(const moy_vol_t *v, const char *rest) {
    size_t rn = strlen(rest);
    for (int i = 0; i < 2 * nroots; i++) {
        mark_t *m = &roots[i / 2].m[i % 2];
        moy_vol_t w;
        const char *at;
        // (a card's names are the same in either case)
        if (m->len >= rn && !m->busy && strcasecmp(m->path + m->len - rn, rest) == 0
            && resolve(m->path, &w, &at) == 0 && w.kind == v->kind && w.fs == v->fs
            && (strcmp(at, rest) == 0 || (v->kind == MOY_VOL_KIND_FAT && strlen(at) == rn))) {
            let_go(m);
        }
    }
}

void moy_fs_let_go(void) {
    for (int i = 0; i < 2 * nroots; i++) {
        mark_t *m = &roots[i / 2].m[i % 2];
        if (m->len != 0 && !m->busy) {
            let_go(m);
        }
    }
}

static int mark_line(char *at, size_t cap, const char *path, uint32_t chars, uint32_t crc) {
    return snprintf(at, cap, STAMP "%lu %lu %s\n", (unsigned long)chars, (unsigned long)crc, path);
}

// The marker naming `path` and its stamp, best effort (a save whose marker
// cannot be written publishes without detection). The save it named is
// finished first where it is not known whole, since only the marker says what
// its backup is for; one that cannot be finished now keeps a line of its own.
static void mark_publish(const char *path, size_t plen, uint32_t chars, uint32_t crc) {
    root_t *r = root_for(path);
    if (r == NULL) {
        return;
    }
    load_mark(r);
    mark_t *last = &r->m[0], *owed = &r->m[1];
    if (finish(owed) || names(owed, path)) {
        owed->len = 0;
    }
    if (!finish(last) && !names(last, path)) {
        mark_t t = *owed;
        *owed = *last;
        *last = t;
    }
    size_t mn = r->len + sizeof(PUBLISH), ln = plen + 32u, on = owed->len ? owed->len + 32u : 0u;
    char *mark = moy_store_alloc(mn);
    char *line = moy_store_alloc(ln + on);
    int rc = MOY_ENOMEM;
    if (mark != NULL && line != NULL) {
        memcpy(mark, r->root, r->len);
        memcpy(mark + r->len, PUBLISH, sizeof(PUBLISH));
        size_t n = (size_t)mark_line(line, ln, path, chars, crc);
        if (on) {                       // whole or not at all: it has a save to lose
            n += (size_t)mark_line(line + n, ln + on - n, owed->path, owed->chars, owed->crc);
        }
        rc = on ? moy_fs_write_bytes(mark, line, n) : moy_fs_write(mark, line, n);
    }
    if (line != NULL) {
        moy_store_free(line, ln + on);
    }
    if (mark != NULL) {
        moy_store_free(mark, mn);
    }
    if (rc == 0) {
        set_mark(last, path, plen, chars, crc);
        last->busy = 1;
    } else {
        last->len = 0;
    }
}

// The save mark_publish began for `path` ended.
static void mark_end(const char *path, int rc) {
    mark_t *m = mark_of(path);
    if (m != NULL) {
        m->busy = 0;
        m->whole = m->whole || rc == 0;
    }
}

// The stamp of a source's text, a piece at a time.
static void src_stamp(moy_fs_src_t *src, uint32_t *chars, uint32_t *crc) {
    sum_t s = {0};
    const char *p;
    size_t n;
    src->rewind(src);
    while ((n = src->next(src, &p)) != 0) {
        sum_add(&s, p, n);
    }
    *chars = s.chars;
    *crc = s.crc;
}

static int publish_bak(const char *path, moy_fs_src_t *src, uint32_t chars, uint32_t crc) {
    size_t bn;
    char *bak = moy_fs_bak_path(path, &bn);
    if (bak == NULL) {
        return MOY_ENOMEM;
    }
    char head[32];
    int hn = snprintf(head, sizeof head, STAMP "%lu %lu\n",
                      (unsigned long)chars, (unsigned long)crc);
    int rc = write_src(bak, head, (size_t)hn, src);
    if (rc != 0) {
        moy_fs_remove(bak);         // free the half-written backup
    }
    moy_store_free(bak, bn);
    return rc;
}

int moy_fs_publish_bak(const char *path, const char *data, size_t n) {
    uint32_t chars, crc;
    mark_t *m = mark_of(path);
    if (m != NULL) {
        finish(m);                      // the backup it may need is about to go
    }
    moy_fs_stamp(data, n, &chars, &crc);
    flat_t f = flat(data, n);
    return publish_bak(path, &f.s, chars, crc);
}

int moy_fs_publish_mark(const char *path, const char *data, size_t n) {
    uint32_t chars, crc, c, k;
    moy_fs_stamp(data, n, &chars, &crc);
    if (!moy_fs_bak_stamp(path, &c, &k) || c != chars || k != crc) {
        return moy_fs_publish(path, data, n);
    }
    mark_publish(path, strlen(path), chars, crc);
    int rc = moy_fs_write(path, data, n);
    mark_end(path, rc);
    return rc;
}

// A save that fails on a file that was not there (a full volume's refusal)
// leaves none of it: not the file cut short, not its backup, not the marker
// that names it. One that fails over an older text keeps the scheme's own
// state, whose backup a read heals from. One whose file another task replaced
// between two pieces (EBUSY) leaves that file, and its own backup goes.
int moy_fs_publish_from(const char *path, moy_fs_src_t *src) {
    uint32_t chars, crc;
    src_stamp(src, &chars, &crc);
    int was = moy_fs_exists(path);
    mark_publish(path, strlen(path), chars, crc);
    int rc = publish_bak(path, src, chars, crc);
    if (rc == 0) {
        rc = write_src(path, NULL, 0, src);
    }
    mark_end(path, rc);
    if (rc == MOY_EBUSY || (rc != 0 && !was)) {
        moy_fs_unmark(path);
        if (rc != MOY_EBUSY) {
            moy_fs_remove(path);
        }
        moy_fs_forget_bak(path);
    }
    return rc;
}

int moy_fs_publish(const char *path, const char *data, size_t n) {
    flat_t f = flat(data, n);
    return moy_fs_publish_from(path, &f.s);
}

static void heal(const char *path, const moy_buf_t *b) {
    set_busy(path, 1);
    set_whole(path, moy_fs_write(path, b->p, b->n) == 0);   // best effort
    set_busy(path, 0);
}

int moy_fs_heal(const char *path) {
    moy_buf_t b;
    int rc = read_bak(path, &b);
    if (rc == 0) {
        heal(path, &b);
        moy_buf_free(&b);
    }
    return rc;
}

static int read_in(const char *path, moy_vol_here_t *here, const char *name,
                   moy_buf_t *out, int strict);

int moy_fs_read(const char *path, const char *at, moy_buf_t *out) {
    return read_in(path, NULL, at, out, 0);
}

int moy_fs_read_strict(const char *path, moy_buf_t *out) {
    return read_in(path, NULL, NULL, out, 1);
}

int moy_fs_read_in(const char *path, moy_vol_here_t *here, const char *name,
                   moy_buf_t *out) {
    return read_in(path, here, name, out, 0);
}

static int read_in(const char *path, moy_vol_here_t *here, const char *name,
                   moy_buf_t *out, int strict) {
    int rc;
    if (here != NULL) {
        const char *at = moy_vol_here_name(here, name);
        rc = at == NULL ? MOY_ENOMEM : moy_fs_read_vol(&here->v, at, (size_t)-1, out);
    } else {
        rc = moy_fs_read_file(name != NULL ? name : path, (size_t)-1, out);
    }
    moy_buf_t rec;
    if (rc != 0) {
        if ((strict && rc != MOY_ENOENT) || read_bak(path, &rec) != 0) {
            return rc;              // the original error
        }
        if (rc == MOY_ENOENT) {     // else it is there: never written over unread
            heal(path, &rec);
        }
        *out = rec;
        return 0;
    }
    uint32_t chars, crc;
    if (!stamp_for(path, &chars, &crc)) {
        return 0;
    }
    if (fits(out->p, out->n, chars, crc)) {
        set_whole(path, 1);
        return 0;
    }
    if (read_bak(path, &rec) != 0) {
        moy_fs_unmark(path);        // a torn backup: keep the file we can read
        return 0;
    }
    if (rec.n >= out->n && memcmp(rec.p, out->p, out->n) == 0) {
        moy_buf_free(out);          // a truncated publish: finish it
        heal(path, &rec);
        *out = rec;
        return 0;
    }
    moy_buf_free(&rec);             // someone else published here
    moy_fs_forget_bak(path);
    moy_fs_unmark(path);
    return 0;
}

// -- the read into the caller's memory ----------------------------------------------
//
// moy_fs_read_in's story, told over files instead of buffers: what it reads
// whole and then checks, this reads in passes, each through the caller's
// memory or PIECE bytes of the stack. The answers and the files left are
// its; the backup is read once more to check it before it is trusted (as
// read_bak checks it before handing it back), and a heal copies it into the
// file before its text is poured, where heal wrote the copy it held.

#define PIECE 128u

static int open_at(const char *path, int mode, moy_vol_file_t **f) {
    moy_vol_t v;
    const char *rest;
    int rc = resolve(path, &v, &rest);
    return rc ? rc : moy_vol_open(&v, rest, mode, f);
}

// `n` bytes of `f`, or as many as it has left in *got.
static int read_full(moy_vol_file_t *f, char *p, size_t n, size_t *got) {
    *got = 0;
    while (*got < n) {
        size_t k = 0;
        int rc = moy_vol_read(f, p + *got, n - *got, &k);
        if (rc != 0) {
            return rc;
        }
        if (k == 0) {
            break;
        }
        *got += k;
    }
    return 0;
}

// The file at `path` from `skip` bytes in, poured into `k` and summed into
// `s`: 0 or an errno value, *refused where the sink refused.
static int pour(const char *path, uint32_t skip, moy_fs_sink_t *k, sum_t *s, int *refused) {
    moy_vol_file_t *f;
    memset(s, 0, sizeof *s);
    *refused = 0;
    int rc = open_at(path, MOY_VOL_READ, &f);
    if (rc != 0) {
        return rc;
    }
    uint32_t size = 0;
    rc = moy_vol_size(f, &size);
    if (rc == 0 && skip) {
        rc = moy_vol_seek(f, skip);
    }
    size_t want = size > skip ? size - skip : 0;
    if (rc == 0) {
        rc = k->begin(k, want);
        *refused = rc != 0;
    }
    while (rc == 0) {
        char probe = 0;
        size_t got = 0, m = 0;
        if (s->n >= want) {         // as long as it said, unless it grew since
            rc = moy_vol_read(f, &probe, 1, &got);
            if (rc != 0 || got == 0) {
                break;
            }
            want = s->n + 4096u;
        }
        char *p = k->room(k, &m);
        if (p == NULL || m == 0) {
            rc = MOY_ENOMEM;
            *refused = 1;
            break;
        }
        if (got) {
            *p = probe;
        } else {
            rc = moy_vol_read(f, p, m < want - s->n ? m : want - s->n, &got);
            if (rc != 0) {
                break;
            }
        }
        sum_add(s, p, got);
        k->took(k, got);
        if (got == 0) {
            break;
        }
    }
    int crc_ = moy_vol_close(f);
    return rc ? rc : crc_;
}

// The backup `bak` as take_bak takes it, read over and never held: 0 and
// where its text starts (*skip: past its stamp line), or MOY_FS_NONE. With
// `cmp`, *same says whether that text starts with the `cmp_n` bytes the file
// `cmp` holds.
static int bak_text(const char *bak, const uint32_t *want, uint32_t *skip,
                    const char *cmp, size_t cmp_n, int *same) {
    char *line = moy_store_alloc(HEAD_MAX);
    if (line == NULL) {
        return MOY_ENOMEM;
    }
    size_t hn = 0;
    uint32_t chars = 0, crc = 0;
    int rc = read_head(bak, line, &hn);
    int stamped = rc == 0 && parse_stamp(line, hn, &chars, &crc);
    moy_store_free(line, HEAD_MAX);
    if (!stamped) {
        return MOY_FS_NONE;         // none, or the power went before its stamp was whole
    }
    if (want == NULL || chars != want[0] || crc != want[1]) {
        return MOY_FS_NONE;         // another save's
    }
    *skip = (uint32_t)hn;
    moy_vol_file_t *f, *g = NULL;
    if (open_at(bak, MOY_VOL_READ, &f) != 0) {
        return MOY_FS_NONE;
    }
    rc = moy_vol_seek(f, *skip);
    int differs = cmp == NULL || open_at(cmp, MOY_VOL_READ, &g) != 0;
    sum_t s = {0};
    char a[PIECE], b[PIECE];
    while (rc == 0) {
        size_t got = 0;
        rc = moy_vol_read(f, a, sizeof a, &got);
        if (rc != 0 || got == 0) {
            break;
        }
        if (!differs && s.n < cmp_n) {
            size_t m = cmp_n - s.n < got ? cmp_n - s.n : got, have = 0;
            differs = read_full(g, b, m, &have) != 0 || have != m || memcmp(a, b, m) != 0;
        }
        sum_add(&s, a, got);
    }
    moy_vol_close(f);
    if (g != NULL) {
        moy_vol_close(g);
    }
    if (rc != 0 || s.chars != chars || s.crc != crc) {
        return MOY_FS_NONE;         // torn: refused, never published
    }
    if (cmp != NULL) {
        *same = !differs && s.n >= cmp_n;
    }
    return 0;
}

// heal's copy, from the backup's text: best effort, 0 once it is whole.
static int heal_from(const char *bak, uint32_t skip, const char *path) {
    moy_vol_file_t *f, *h;
    int rc = open_at(bak, MOY_VOL_READ, &f);
    if (rc != 0) {
        return rc;
    }
    rc = moy_vol_seek(f, skip);
    set_busy(path, 1);
    if (rc == 0 && (rc = open_at(path, MOY_VOL_WRITE, &h)) == 0) {
        char a[PIECE];
        size_t got = 0;
        while ((rc = moy_vol_read(f, a, sizeof a, &got)) == 0 && got > 0
               && (rc = moy_vol_write(h, a, got)) == 0) {
        }
        int shut = moy_vol_close(h);
        rc = rc ? rc : shut;
    }
    moy_vol_close(f);
    set_busy(path, 0);
    set_whole(path, rc == 0);
    return rc;
}

// The save `m` names, whole in its file: 1 where it is, or was made so from
// its backup, or nothing can make it so; 0 while it is being written, and
// where the memory or the medium refused. It holds no file's text. A file
// that is not there was never begun, or was moved or deleted: it stays away,
// since a write cut short leaves its file there, however short.
static int finish(mark_t *m) {
    if (m->len == 0 || m->whole) {
        return 1;
    }
    if (m->busy) {
        return 0;
    }
    moy_vol_file_t *f;
    sum_t s = {0};
    int rc = open_at(m->path, MOY_VOL_READ, &f), same = 0;
    if (rc == 0) {
        char a[PIECE];
        size_t got = 0;
        while ((rc = moy_vol_read(f, a, sizeof a, &got)) == 0 && got > 0) {
            sum_add(&s, a, got);
        }
        moy_vol_close(f);
    }
    if (rc == 0 && (s.chars != m->chars || s.crc != m->crc)) {
        uint32_t skip = 0, want[2] = { m->chars, m->crc };
        size_t bn;
        char *bak = moy_fs_bak_path(m->path, &bn);
        rc = bak == NULL ? MOY_ENOMEM
             : bak_text(bak, want, &skip, m->path, s.n, &same);
        if (rc == 0 && (same || s.n == 0)) {
            rc = heal_from(bak, skip, m->path);
        } else if (rc != MOY_ENOMEM) {
            rc = 0;                     // no backup of this save, or another's file
        }
        if (bak != NULL) {
            moy_store_free(bak, bn);
        }
        m->whole = rc == 0;
        return rc == 0;
    }
    m->whole = rc != MOY_ENOMEM;        // (one that will not read is not ours to write)
    return m->whole;
}

// Whether the save `m` names may be torn, by two stats: its file as long as
// its backup's text was written to the end, since a card's folder entry takes
// the length when the file is closed. By one on littlefs, which replaces a
// file whole: a new one alone is empty until then.
static int looks_torn(const mark_t *m) {
    moy_vol_t v;
    const char *rest;
    moy_vol_stat_t st = {0}, sb;
    size_t bn;
    if (m->len == 0 || resolve(m->path, &v, &rest) != 0) {
        return 0;
    }
    int rc = moy_vol_stat(&v, rest, &st);
    if (v.kind == MOY_VOL_KIND_LFS2) {
        return rc == 0 && st.size == 0 && m->chars != 0;
    }
    char *bak = moy_fs_bak_path(m->path, &bn);
    int has = bak != NULL && moy_fs_stat(bak, &sb) == 0;
    if (bak != NULL) {
        moy_store_free(bak, bn);
    }
    int hn = snprintf(NULL, 0, STAMP "%lu %lu\n", (unsigned long)m->chars, (unsigned long)m->crc);
    return rc == 0 && (bak == NULL || (has && st.size + (uint32_t)hn != sb.size));
}

// The marker read, once since the boot: as its root is registered, before any
// file under it is read, so every reader finds the save it names whole.
static void load_mark(root_t *r) {
    if (r->read) {
        return;
    }
    size_t pn;
    char *p = join(r->root, r->len, PUBLISH, &pn);
    moy_buf_t b = { NULL, 0 };
    int rc = p == NULL ? MOY_ENOMEM : moy_fs_read_file(p, 2u * HEAD_MAX, &b);
    r->read = rc != MOY_ENOMEM && rc != MOY_ENODEV;
    size_t at = 0;
    for (int i = 0; rc == 0 && i < 2 && at < b.n; i++) {
        const char *nl = memchr(b.p + at, '\n', b.n - at), *mp;
        size_t n = nl != NULL ? (size_t)(nl - b.p) + 1u - at : b.n - at, ml;
        uint32_t chars, crc;
        if (parse_mark(b.p + at, n, &chars, &crc, &mp, &ml)) {
            set_mark(&r->m[i], mp, ml, chars, crc);
        }
        at += n;
    }
    moy_buf_free(&b);
    if (p != NULL) {
        moy_store_free(p, pn);
    }
    for (int i = 0; i < 2; i++) {
        if (looks_torn(&r->m[i])) {
            finish(&r->m[i]);
        }
    }
}

int moy_fs_read_into(const char *path, moy_fs_sink_t *k) {
    sum_t got;
    int refused, same = 0;
    uint32_t skip = 0;
    int rc = pour(path, 0, k, &got, &refused);
    if (refused) {
        return rc;
    }
    uint32_t want[2];
    int known = stamp_for(path, &want[0], &want[1]);
    if (rc == 0 && (!known || (got.chars == want[0] && got.crc == want[1]))) {
        if (known) {
            set_whole(path, 1);
        }
        return 0;
    }
    size_t bn;
    char *bak = moy_fs_bak_path(path, &bn);
    int r = bak == NULL ? MOY_ENOMEM
            : bak_text(bak, known ? want : NULL, &skip, rc ? NULL : path, got.n, &same);
    if (rc != 0 || (r == 0 && same)) {
        // the file cannot be read, or a truncated publish: finish it
        if (r == 0) {
            sum_t s;
            if (rc == 0 || rc == MOY_ENOENT) {      // else it is there, unread
                heal_from(bak, skip, path);
            }
            int r2 = pour(bak, skip, k, &s, &refused);
            rc = r2 == 0 || refused || rc == 0 ? r2 : rc;   // else the file's own error
        }
    } else if (r != 0) {
        moy_fs_unmark(path);        // a torn backup: keep the file we can read
    } else {
        moy_fs_forget_bak(path);    // someone else published here
        moy_fs_unmark(path);
    }
    if (bak != NULL) {
        moy_store_free(bak, bn);
    }
    return rc;
}

// Whether `a` and `b` name entries of one folder.
static int same_folder(const char *a, const char *b) {
    const char *sa = strrchr(a, '/'), *sb = strrchr(b, '/');
    size_t na = sa ? (size_t)(sa - a) : 0, nb = sb ? (size_t)(sb - b) : 0;
    return na == nb && memcmp(a, b, na) == 0;
}

int moy_fs_claim(const char *path, const char *dest, uint32_t chars,
                 uint32_t crc) {
    moy_vol_t v;
    const char *rest;
    // littlefs (2.11) cut between the two commits of a rename across folders
    // loses the source folder's other entries -- the live file beside the
    // backup -- so there the claim declines and the caller writes its copy.
    if (resolve(path, &v, &rest) != 0
        || (v.kind == MOY_VOL_KIND_LFS2 && !same_folder(path, dest))) {
        return 0;
    }
    uint32_t c, k;
    if (!moy_fs_bak_stamp(path, &c, &k) || c != chars || k != crc) {
        return 0;
    }
    size_t bn;
    char *bak = moy_fs_bak_path(path, &bn);
    if (bak == NULL) {
        return 0;
    }
    // `dest` is replaced, as os.rename replaces it on every VFS: a
    // snapshot left by a journal line a power cut tore is an orphan.
    int rc = rename2(bak, dest, 1);
    moy_store_free(bak, bn);
    return rc == 0;
}

int moy_store_skip(const char *name, size_t n, int history) {
    // The browser console's pack (the web_console cart's, native/moy_net/moy_page.h)
    // is fetched again by the digest its manifest names, never carried. A theme's
    // text that isn't finished (runtime/editors/theme_editor.py) is its
    // person's as the journal is: in their backup, and in a browser's own store.
    static const char *const dirs[] = { "thumbs", "__pycache__", "moybyte_web.pack",
                                        "theme.draft", "journal", "journal.jsonl" };
    for (int i = 0; i < 6; i++) {
        if ((i < 3 || !history) && strlen(dirs[i]) == n && memcmp(name, dirs[i], n) == 0) {
            return 1;
        }
    }
    return moy_fs_bak_name(name, n) || (n >= 4 && memcmp(name + n - 4, ".tmp", 4) == 0);
}
