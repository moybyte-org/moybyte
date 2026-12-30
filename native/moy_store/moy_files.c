// A compiled cart's written files (moy_files.h has the rules).

#include "moy_cold.h"
#include <stdio.h>
#include <string.h>

#include "moy_codec.h"
#include "moy_files.h"
#include "moy_vol.h"

#define PART "~part"
#define DONE "~done"
#define SUFFIX 5                        // strlen(PART), strlen(DONE)
#define FULL 512                        // the longest full path a session composes
#define STAGE_PIECE 4096u               // a staged write's bytes between two looks at who waits
#define MOUNT_PREFIX 24

// -- the folder grants ---------------------------------------------------------

#define CART_MOUNTS 2                   // the grants one session reads

// The table is made at the first grant, from the store's lasting blocks (in
// PSRAM on a board): a static one held 8 KB of an S3's internal SRAM.
typedef struct {
    char cart[FULL], prefix[MOUNT_PREFIX], dir[FULL];
} mount_t;
static mount_t *s_mounts;

static size_t cart_len(const char *cart_path) {
    size_t n = strlen(cart_path);
    while (n > 0 && cart_path[n - 1] == '/') {
        n--;
    }
    return n;
}

static int is_cart(int i, const char *cart_path, size_t n) {
    return s_mounts != NULL && s_mounts[i].cart[0] && strlen(s_mounts[i].cart) == n
           && memcmp(s_mounts[i].cart, cart_path, n) == 0;
}

int moy_files_mount(const char *cart_path, const char *prefix, const char *dir) {
    size_t n = cart_len(cart_path);
    if (dir == NULL) {
        for (int i = 0; i < MOY_FILES_MOUNTS; i++) {
            if (is_cart(i, cart_path, n)) {
                s_mounts[i].cart[0] = 0;
            }
        }
        return 0;
    }
    if (n >= FULL || !*prefix || strlen(prefix) >= MOUNT_PREFIX || strlen(dir) >= FULL) {
        return -1;
    }
    if (s_mounts == NULL) {
        s_mounts = moy_store_keep(sizeof(mount_t) * MOY_FILES_MOUNTS);
        if (s_mounts == NULL) {
            return -1;
        }
        memset(s_mounts, 0, sizeof(mount_t) * MOY_FILES_MOUNTS);
    }
    int i = 0;
    while (i < MOY_FILES_MOUNTS && s_mounts[i].cart[0]) {
        i++;
    }
    if (i == MOY_FILES_MOUNTS) {
        memmove(&s_mounts[0], &s_mounts[1], sizeof(s_mounts[0]) * (MOY_FILES_MOUNTS - 1));
        i = MOY_FILES_MOUNTS - 1;
    }
    memcpy(s_mounts[i].cart, cart_path, n);
    s_mounts[i].cart[n] = 0;
    strcpy(s_mounts[i].prefix, prefix);
    strcpy(s_mounts[i].dir, dir);
    return 0;
}

size_t moy_files_mounts_take(const char *cart_path, char *list, size_t n) {
    size_t o = 0, i = 0;
    moy_files_mount(cart_path, "", NULL);
    while (i < n) {
        size_t e = i;
        while (e < n && list[e]) {
            e++;
        }
        char *sep = memchr(list + i, MOY_FILES_MOUNT_SEP, e - i);
        if (sep != NULL && sep > list + i && (size_t)(sep - list - i) < MOUNT_PREFIX
            && e - (size_t)(sep + 1 - list) < FULL) {
            char prefix[MOUNT_PREFIX], dir[FULL];
            memcpy(prefix, list + i, (size_t)(sep - list - i));
            prefix[sep - list - i] = 0;
            memcpy(dir, sep + 1, e - (size_t)(sep + 1 - list));
            dir[e - (size_t)(sep + 1 - list)] = 0;
            moy_files_mount(cart_path, prefix, dir);
        } else if (sep == NULL) {
            if (o != i) {
                memmove(list + o, list + i, e - i);
            }
            o += e - i;
            if (e < n) {
                list[o++] = 0;
            }
        }
        i = e + 1;
    }
    while (o > 0 && list[o - 1] == 0) {
        o--;
    }
    memset(list + o, 0, n - o);
    return o;
}

// -- the key -------------------------------------------------------------------

static int kept(uint8_t c) {
    return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-';
}

static size_t encode(const uint8_t *path, size_t n, int first_out, char *out, size_t cap) {
    static const char HEX[] = "0123456789abcdef";
    size_t o = 0;
    for (size_t i = 0; i < n; i++) {
        uint8_t c = path[i];
        int keep = kept(c) || (c == '.' && i > 0 && i + 1 < n);
        if (keep && !(i == 0 && first_out)) {
            if (o + 1 >= cap) {
                return 0;
            }
            out[o++] = (char)c;
        } else {
            if (o + 3 >= cap) {
                return 0;
            }
            out[o++] = '%';
            out[o++] = HEX[c >> 4];
            out[o++] = HEX[c & 15];
        }
    }
    if (o >= cap) {
        return 0;
    }
    out[o] = 0;
    return o;
}

static int device_stem(const char *k, size_t n) {
    size_t s = 0;
    while (s < n && k[s] != '.') {
        s++;
    }
    static const char *const DEV[] = { "con", "prn", "aux", "nul" };
    if (s == 3) {
        for (size_t i = 0; i < 4; i++) {
            if (memcmp(k, DEV[i], 3) == 0) {
                return 1;
            }
        }
    }
    return s == 4 && (memcmp(k, "com", 3) == 0 || memcmp(k, "lpt", 3) == 0)
           && k[3] >= '1' && k[3] <= '9';
}

size_t moy_files_key(const uint8_t *path, size_t n, char *out, size_t cap) {
    size_t k = encode(path, n, 0, out, cap);
    if (k != 0 && device_stem(out, k)) {
        k = encode(path, n, 1, out, cap);
    }
    return k;
}

int moy_files_path_of(const char *name, size_t n, uint8_t *out, size_t cap) {
    size_t o = 0;
    if (n == 0) {
        return -1;
    }
    for (size_t i = 0; i < n; i++) {
        uint8_t c = (uint8_t)name[i];
        int v;
        if (c == '%') {
            int hi = i + 2 < n ? moy_hex_value((unsigned char)name[i + 1]) : -1;
            int lo = i + 2 < n ? moy_hex_value((unsigned char)name[i + 2]) : -1;
            if (hi < 0 || lo < 0) {
                return -1;
            }
            v = hi << 4 | lo;
            i += 2;
        } else if (kept(c) || c == '.') {
            v = c;
        } else {
            return -1;                  // '~', and anything no key holds
        }
        if (o >= cap) {
            return -1;
        }
        out[o++] = (uint8_t)v;
    }
    return (int)o;
}

int moy_files_folder(const char *cart_path, char *out, size_t cap) {
    size_t n = strlen(cart_path);
    while (n > 0 && cart_path[n - 1] == '/') {
        n--;
    }
    // root/folder at the last '/'; no '/' is a folder in the root "".
    size_t slash = n;
    while (slash > 0 && cart_path[slash - 1] != '/') {
        slash--;
    }
    const char *folder = cart_path + slash;
    size_t fn = n - slash;
    size_t root_n = slash > 0 ? slash - 1 : 0;
    if (fn > 4 && memcmp(folder + fn - 4, ".moy", 4) == 0) {
        fn -= 4;
    }
    // The root's parent: the root up to its own last '/', or the root itself
    // when it has none (cart_files.py's _sibling_path, rsplit's rule).
    size_t parent = root_n;
    while (parent > 0 && cart_path[parent - 1] != '/') {
        parent--;
    }
    parent = parent > 0 ? parent - 1 : root_n;
    int w = parent > 0
        ? snprintf(out, cap, "%.*s/apps/%.*s", (int)parent, cart_path, (int)fn, folder)
        : snprintf(out, cap, "apps/%.*s", (int)fn, folder);
    return w < 0 || (size_t)w >= cap ? -1 : 0;
}

// -- a set of byte strings, sorted bytewise ------------------------------------

typedef struct {
    uint8_t **v;                        // each: a uint16 length, then the bytes
    uint32_t n, cap;
} bset_t;

static size_t blen(const uint8_t *e) {
    return (size_t)e[0] | (size_t)e[1] << 8;
}

static int bcmp_(const uint8_t *a, size_t an, const uint8_t *b, size_t bn) {
    size_t m = an < bn ? an : bn;
    int c = memcmp(a, b, m);
    if (c != 0) {
        return c;
    }
    return an < bn ? -1 : an > bn ? 1 : 0;
}

// The first index whose entry is not below `s`.
static uint32_t bset_lower(const bset_t *s, const uint8_t *b, size_t n) {
    uint32_t lo = 0, hi = s->n;
    while (lo < hi) {
        uint32_t mid = (lo + hi) / 2;
        if (bcmp_(s->v[mid] + 2, blen(s->v[mid]), b, n) < 0) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return lo;
}

static int bset_has(const bset_t *s, const uint8_t *b, size_t n) {
    uint32_t i = bset_lower(s, b, n);
    return i < s->n && bcmp_(s->v[i] + 2, blen(s->v[i]), b, n) == 0;
}

// 0, or -1 with no memory. An entry already there is not added again.
static int bset_add(bset_t *s, const uint8_t *b, size_t n) {
    if (n > 0xFFFFu) {
        return -1;
    }
    uint32_t i = bset_lower(s, b, n);
    if (i < s->n && bcmp_(s->v[i] + 2, blen(s->v[i]), b, n) == 0) {
        return 0;
    }
    if (s->n == s->cap) {
        uint32_t cap = s->cap ? s->cap * 2u : 16u;
        uint8_t **v = moy_store_keep(cap * sizeof(uint8_t *));
        if (v == NULL) {
            return -1;
        }
        if (s->v != NULL) {
            memcpy(v, s->v, s->n * sizeof(uint8_t *));
            moy_store_free(s->v, s->cap * sizeof(uint8_t *));
        }
        s->v = v;
        s->cap = cap;
    }
    uint8_t *e = moy_store_keep(n + 2);
    if (e == NULL) {
        return -1;
    }
    e[0] = (uint8_t)n;
    e[1] = (uint8_t)(n >> 8);
    memcpy(e + 2, b, n);
    memmove(s->v + i + 1, s->v + i, (s->n - i) * sizeof(uint8_t *));
    s->v[i] = e;
    s->n++;
    return 0;
}

static void bset_del(bset_t *s, const uint8_t *b, size_t n) {
    uint32_t i = bset_lower(s, b, n);
    if (i < s->n && bcmp_(s->v[i] + 2, blen(s->v[i]), b, n) == 0) {
        moy_store_free(s->v[i], blen(s->v[i]) + 2);
        memmove(s->v + i, s->v + i + 1, (s->n - i - 1) * sizeof(uint8_t *));
        s->n--;
    }
}

static void bset_free(bset_t *s) {
    for (uint32_t i = 0; i < s->n; i++) {
        moy_store_free(s->v[i], blen(s->v[i]) + 2);
    }
    if (s->v != NULL) {
        moy_store_free(s->v, s->cap * sizeof(uint8_t *));
    }
    memset(s, 0, sizeof(*s));
}

// -- the session ---------------------------------------------------------------

struct moy_files {
    char cart[FULL];
    char dir[FULL];
    struct {
        char prefix[MOUNT_PREFIX];      // a grant's (moy_files_mount), "" for none
        char dir[FULL];
    } m[CART_MOUNTS];
    bset_t written;
    bset_t shipped;                     // the cart folder's own, walked once
    bset_t names;                       // shipped and written, built on demand
    uint8_t walked, listed, made;
    uint8_t unread;                     // what is written would not list: nothing is written over it
    uint8_t writing;                    // the writes between their begin and their end: no file is held
    moy_vol_file_t *held;               // the file the last read opened
    uint32_t held_size;                 // its size, read once at its open
    char held_path[FULL];
};

static int vol(const char *path, moy_vol_t *v, const char **rest) {
    return moy_vol_at(path, v, rest);
}

static int fs_remove(const char *path) {
    moy_vol_t v;
    const char *r;
    return vol(path, &v, &r) != 0 ? MOY_ENODEV : moy_vol_remove(&v, r);
}

static int fs_mkdir(const char *path) {
    moy_vol_t v;
    const char *r;
    return vol(path, &v, &r) != 0 ? MOY_ENODEV : moy_vol_mkdir(&v, r);
}

static int fs_is_dir(const char *path) {
    moy_vol_t v;
    const char *r;
    moy_vol_stat_t st;
    return vol(path, &v, &r) == 0 && moy_vol_stat(&v, r, &st) == 0 && st.is_dir;
}

// `src` over `dst`, as the medium allows (moy_vol_replace).
static int fs_replace(const char *src, const char *dst) {
    moy_vol_t v;
    const char *rs, *rd;
    if (vol(src, &v, &rs) != 0) {
        return MOY_ENODEV;
    }
    moy_vol_t v2;
    if (vol(dst, &v2, &rd) != 0 || v2.fs != v.fs || v2.kind != v.kind) {
        return MOY_EXDEV;
    }
    return moy_vol_replace(&v, rs, rd);
}

static int fs_rename(const char *src, const char *dst) {
    moy_vol_t v, v2;
    const char *rs, *rd;
    if (vol(src, &v, &rs) != 0 || vol(dst, &v2, &rd) != 0) {
        return MOY_ENODEV;
    }
    return moy_vol_rename(&v, rs, rd);
}

// `name` away where it is a second name of `keep`'s bytes (moy_vol_untwin).
static int fs_untwin(const char *keep, const char *name) {
    moy_vol_t v, v2;
    const char *rk, *rn;
    return vol(keep, &v, &rk) == 0 && vol(name, &v2, &rn) == 0 ? moy_vol_untwin(&v, rk, rn)
                                                              : MOY_ENODEV;
}

typedef struct {
    bset_t *names;                      // the entries, as their bytes
    bset_t *dirs;                       // and which of them are folders
    int bad;
} listing_t;

static int one_entry(void *ctx, const char *name, size_t len, int is_dir, uint32_t size) {
    listing_t *l = ctx;
    (void)size;
    if (bset_add(l->names, (const uint8_t *)name, len) != 0
        || (is_dir && bset_add(l->dirs, (const uint8_t *)name, len) != 0)) {
        l->bad = 1;
        return 1;
    }
    return 0;
}

// The folder's entries: 0, or an errno (the folder is absent, or no memory).
static int list_dir(const char *path, bset_t *names, bset_t *dirs) {
    moy_vol_t v;
    const char *r;
    listing_t l = { names, dirs, 0 };
    if (vol(path, &v, &r) != 0) {
        return MOY_ENODEV;
    }
    int rc = moy_vol_list(&v, r, one_entry, &l);
    return l.bad ? MOY_ENOMEM : rc;
}

static int join(char *out, size_t cap, const char *dir, const char *name, size_t n,
                const char *suffix) {
    int w = snprintf(out, cap, "%s/%.*s%s", dir, (int)n, name, suffix);
    return w < 0 || (size_t)w >= cap ? -1 : 0;
}

// THE STAGES ON THEIR WAY (moy_files.h, A WRITE IN THREE STEPS), under the
// store's lock: a stage lets the lock go between its pieces, and the file it
// has open is no other op's to remove or to open meanwhile. A task stages one
// file at a time, so a row a raised stage left is its task's next stage's to
// take; with every row taken a stage is refused.
#define STAGES 4
#define SETTLE_RESTS 512                // a settle's most: past the longest write's pieces

static struct {
    uintptr_t who;                      // the staging task, 0 for a free row
    uint32_t part, dir;                 // its staging file's path and its folder's, hashed
} s_staging[STAGES];

static uint32_t hash(const char *s, size_t n) {
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < n; i++) {
        h = (h ^ (uint8_t)s[i]) * 16777619u;
    }
    return h;
}

// Whether another task stages the file `part`, or with `dir` one in it, or
// with neither any.
static int staging(const char *part, const char *dir) {
    const char *of = dir != NULL ? dir : part;
    uint32_t h = of != NULL ? hash(of, strlen(of)) : 0u;
    uintptr_t me = moy_store_me();
    for (int i = 0; i < STAGES; i++) {
        if (s_staging[i].who != 0 && s_staging[i].who != me
            && (of == NULL || (dir != NULL ? s_staging[i].dir : s_staging[i].part) == h)) {
            return 1;
        }
    }
    return 0;
}

void moy_files_settle(const char *dir) {
    for (int i = 0; i < SETTLE_RESTS && staging(NULL, dir); i++) {
        moy_store_tick();               // a megabyte on a slow card is no hang
        moy_store_rest();
    }
}

static int ends(const uint8_t *s, size_t n, const char *suffix) {
    return n >= SUFFIX && memcmp(s + n - SUFFIX, suffix, SUFFIX) == 0;
}

static int fs_exists(const char *path) {
    moy_vol_t v;
    const char *r;
    moy_vol_stat_t st;
    return vol(path, &v, &r) == 0 && moy_vol_stat(&v, r, &st) == 0;
}

// The key a staging file `part` is for, with `suffix`, in `out` (of FULL).
static void named(char *out, const char *part, const char *suffix) {
    size_t n = strlen(part) - SUFFIX;
    memcpy(out, part, n);
    strcpy(out + n, suffix);
}

// The write before the one `part` stages, where a cut or a card that refused
// a write left it between its renames: `part` as a second name of its file
// goes, and a "~done" is put in its place.
static void finish(const char *part) {
    char done[FULL], base[FULL];
    named(done, part, DONE);
    named(base, part, "");
    if (fs_exists(part)) {
        fs_untwin(done, part);
        fs_untwin(base, part);
    }
    if (fs_exists(done)) {
        fs_replace(done, base);
    }
}

// What a power loss left, put right, and what is written, known.
static void recover(moy_files_t *f) {
    bset_t names = { 0 }, dirs = { 0 };
    char a[FULL];
    moy_files_settle(f->dir);
    int rc = list_dir(f->dir, &names, &dirs);
    if (rc != 0) {
        f->unread = !moy_vol_absent(rc);
        bset_free(&names);
        bset_free(&dirs);
        return;
    }
    f->made = 1;
    for (uint32_t i = 0; i < names.n; i++) {
        const uint8_t *e = names.v[i] + 2;
        size_t n = blen(names.v[i]);
        if (ends(e, n, DONE) || ends(e, n, PART)) {
            if (join(a, sizeof(a), f->dir, (const char *)e, n - SUFFIX, PART) == 0
                && !staging(a, NULL)) {
                finish(a);
                if (ends(e, n, PART)) {
                    fs_remove(a);
                }
            }
        }
    }
    bset_free(&names);
    bset_free(&dirs);
    f->unread = list_dir(f->dir, &names, &dirs) != 0;
    if (!f->unread) {
        uint8_t p[MOY_FILES_PATH];
        for (uint32_t i = 0; i < names.n; i++) {
            int pn = moy_files_path_of((const char *)names.v[i] + 2, blen(names.v[i]), p,
                                       sizeof(p));
            if (pn >= 0) {
                bset_add(&f->written, p, (size_t)pn);
            }
        }
    }
    bset_free(&names);
    bset_free(&dirs);
}

moy_files_t *moy_files_open(const char *cart_path) {
    moy_files_t *f = moy_store_keep(sizeof(*f));
    if (f == NULL) {
        return NULL;
    }
    memset(f, 0, sizeof(*f));
    size_t n = strlen(cart_path);
    while (n > 0 && cart_path[n - 1] == '/') {
        n--;
    }
    if (n >= sizeof(f->cart) || moy_files_folder(cart_path, f->dir, sizeof(f->dir)) != 0) {
        moy_store_free(f, sizeof(*f));
        return NULL;
    }
    memcpy(f->cart, cart_path, n);
    f->cart[n] = 0;
    for (int i = 0, k = 0; i < MOY_FILES_MOUNTS && k < CART_MOUNTS; i++) {
        if (is_cart(i, f->cart, n)) {
            strcpy(f->m[k].prefix, s_mounts[i].prefix);
            strcpy(f->m[k].dir, s_mounts[i].dir);
            k++;
        }
    }
    recover(f);
    return f;
}

// The held file closed: a write or an erase may replace what it reads.
static void forget(moy_files_t *f) {
    if (f->held != NULL) {
        moy_vol_close(f->held);
        f->held = NULL;
    }
    f->held_path[0] = 0;
}

void moy_files_close(moy_files_t *f) {
    if (f == NULL) {
        return;
    }
    forget(f);
    bset_free(&f->written);
    bset_free(&f->shipped);
    bset_free(&f->names);
    moy_store_free(f, sizeof(*f));
}

int moy_files_where(moy_files_t *f, const uint8_t *path, size_t n, char *out, size_t cap) {
    char k[3 * MOY_FILES_PATH + 1];
    if (!bset_has(&f->written, path, n) || moy_files_key(path, n, k, sizeof(k)) == 0) {
        return 0;
    }
    int w = snprintf(out, cap, "%s/%s", f->dir, k);
    return w < 0 || (size_t)w >= cap ? 0 : 1;
}

// read's contract on the file at `full`, through the held file: its bytes from
// `offset`, at most `len`, or with `len` 0 how many remain. -1 when the file
// will not open; a failed read reads 0.
static int32_t held_read_(moy_files_t *f, const char *full, uint32_t offset, uint8_t *dst,
                          uint32_t len);

static int32_t held_read(moy_files_t *f, const char *full, uint32_t offset, uint8_t *dst,
                         uint32_t len) {
    int32_t got = held_read_(f, full, offset, dst, len);
    if (f->writing) {
        forget(f);                      // the write's bytes may replace it off this task
    }
    return got;
}

static int32_t held_read_(moy_files_t *f, const char *full, uint32_t offset, uint8_t *dst,
                          uint32_t len) {
    if (f->held == NULL || strcmp(f->held_path, full) != 0) {
        moy_vol_t v;
        const char *r;
        forget(f);
        size_t n = strlen(full);
        if (n >= sizeof(f->held_path) || vol(full, &v, &r) != 0
            || moy_vol_open(&v, r, MOY_VOL_READ | MOY_VOL_HELD, &f->held) != 0) {
            f->held = NULL;
            return -1;
        }
        // The size is read once, here: on a FAT card it is the directory
        // entry's, so a cart streaming its data file in chunks pays one open.
        if (moy_vol_size(f->held, &f->held_size) != 0) {
            forget(f);
            return -1;
        }
        memcpy(f->held_path, full, n + 1);
    }
    if (f->held_size <= offset) {
        return 0;
    }
    uint32_t left = f->held_size - offset;
    if (len == 0) {
        return left > INT32_MAX ? INT32_MAX : (int32_t)left;
    }
    size_t got = 0;
    if (moy_vol_seek(f->held, offset) != 0
        || moy_vol_read(f->held, dst, len < left ? len : left, &got) != 0) {
        forget(f);
        return 0;
    }
    return (int32_t)got;
}

int32_t moy_files_read(moy_files_t *f, const char *name, uint32_t offset, uint8_t *dst,
                       uint32_t len) {
    char full[FULL];
    int w = -1;
    for (int i = 0; i < CART_MOUNTS && w < 0; i++) {
        const char *p = f->m[i].prefix;
        size_t pn = strlen(p);
        if (pn == 0) {
            continue;
        }
        if (p[pn - 1] != '/' && strcmp(name, p) == 0) {
            w = snprintf(full, sizeof(full), "%s", f->m[i].dir);      // one file
        } else if (p[pn - 1] == '/' && strncmp(name, p, pn) == 0) {
            w = snprintf(full, sizeof(full), "%s/%s", f->m[i].dir, name + pn);
        }
    }
    if (w < 0) {
        w = snprintf(full, sizeof(full), "%s/%s", f->cart, name);
    }
    if (w < 0 || (size_t)w >= sizeof(full)) {
        return 0;
    }
    int32_t r = held_read(f, full, offset, dst, len);
    return r < 0 ? 0 : r;
}

int32_t moy_files_read_written(moy_files_t *f, const uint8_t *path, size_t n, uint32_t offset,
                               uint8_t *dst, uint32_t len) {
    char full[FULL];
    if (!moy_files_where(f, path, n, full, sizeof(full))) {
        return -1;
    }
    int32_t r = held_read(f, full, offset, dst, len);
    return r < 0 ? 0 : r;
}

int moy_files_there(moy_files_t *f, const uint8_t *path, size_t n) {
    char k[3 * MOY_FILES_PATH + 1], full[FULL];
    size_t kn = moy_files_key(path, n, k, sizeof(k));
    moy_vol_t v;
    const char *r;
    moy_vol_stat_t st;
    if (kn == 0 || join(full, sizeof(full), f->dir, k, kn, "") != 0 || vol(full, &v, &r) != 0) {
        return -1;
    }
    int rc = moy_vol_stat(&v, r, &st);
    return rc == 0 ? 1 : rc == MOY_ENOENT ? 0 : -1;
}

// The folder made, with its two parents: 0, or MOY_ENOSPC when it is not there
// after.
static int ensure(moy_files_t *f) {
    if (f->made) {
        return 0;
    }
    char root[FULL], parent[FULL];
    snprintf(root, sizeof(root), "%s", f->dir);
    char *s = strrchr(root, '/');
    if (s != NULL) {
        *s = 0;
    }
    snprintf(parent, sizeof(parent), "%s", root);
    s = strrchr(parent, '/');
    if (s != NULL) {
        *s = 0;
    }
    fs_mkdir(parent);
    fs_mkdir(root);
    fs_mkdir(f->dir);
    if (!fs_is_dir(f->dir)) {
        return MOY_ENOSPC;
    }
    f->made = 1;
    return 0;
}

static int32_t answer(int err) {
    return err == MOY_ENOSPC ? MOY_FILES_NO_ROOM : MOY_FILES_FAILED;
}

static int32_t ready(moy_files_t *f, const uint8_t *path, size_t n, char *part, size_t cap) {
    char k[3 * MOY_FILES_PATH + 1];
    size_t kn = moy_files_key(path, n, k, sizeof(k));
    if (kn == 0 || join(part, cap, f->dir, k, kn, PART) != 0) {
        return MOY_FILES_FAILED;
    }
    if (f->unread) {
        return MOY_FILES_FAILED;        // the path may be one the cart wrote and never heard of
    }
    forget(f);
    int rc = ensure(f);
    return rc != 0 ? answer(rc) : 0;
}

int32_t moy_files_write_begin(moy_files_t *f, const uint8_t *path, size_t n, char *part,
                              size_t cap) {
    int32_t r = ready(f, path, n, part, cap);
    f->writing += r == 0;
    return r;
}

static int32_t stage(const char *part, const uint8_t *data, uint32_t len) {
    moy_vol_t v;
    const char *r;
    moy_vol_file_t *fh = NULL;
    int rc = vol(part, &v, &r);
    if (rc == 0) {
        rc = moy_vol_open(&v, r, MOY_VOL_WRITE, &fh);
    }
    if (rc == 0) {
        // A piece at a time, the lock let go between two where a task waits
        // for it (moy_vol.h): a long write holds no one for more than a piece.
        int wr = 0;
        for (uint32_t at = 0; wr == 0 && at < len; at += STAGE_PIECE) {
            if (at != 0) {
                moy_store_yield();
            }
            uint32_t n = len - at < STAGE_PIECE ? len - at : STAGE_PIECE;
            wr = moy_vol_write(fh, data + at, n);
        }
        moy_store_yield();              // the close writes the entry and the chain
        int cl = moy_vol_close(fh);
        rc = wr != 0 ? wr : cl;
    }
    if (rc != 0) {
        fs_remove(part);
        return answer(rc);
    }
    return 0;
}

// The staged file made the written copy: "<key>~part" to "<key>~done", then
// over "<key>".
static int32_t publish(const char *part) {
    char base[FULL], done[FULL];
    named(done, part, DONE);
    named(base, part, "");
    // The lock let go between the steps as between the pieces: on a card
    // behind the panel's bus (the T-Deck) a frame waits for one, not for all.
    moy_store_yield();
    int rc = fs_rename(part, done);     // no "~done" is in its way: `finish`
    if (rc != 0 && fs_untwin(done, part) == 0) {
        rc = 0;                         // named, by a rename the card refused after
    }
    if (rc == 0) {
        moy_store_yield();
        rc = fs_replace(done, base);
    }
    return rc != 0 ? answer(rc) : 0;
}

int32_t moy_files_write_bytes(const char *part, const uint8_t *data, uint32_t len) {
    uintptr_t me = moy_store_me();
    int at = -1;
    for (int i = 0; i < STAGES; i++) {
        if (s_staging[i].who == me) {
            s_staging[i].who = 0;
        }
        if (s_staging[i].who == 0 && at < 0) {
            at = i;
        }
    }
    size_t pn = strlen(part);
    if (at < 0 || pn >= FULL || !ends((const uint8_t *)part, pn, PART) || staging(part, NULL)) {
        return MOY_FILES_FAILED;        // another write of the file is on its way
    }
    const char *name = strrchr(part, '/');
    s_staging[at].part = hash(part, strlen(part));
    s_staging[at].dir = hash(part, name != NULL ? (size_t)(name - part) : 0u);
    s_staging[at].who = me;
    finish(part);
    int32_t got = stage(part, data, len);
    if (got == 0) {
        got = publish(part);
    }
    s_staging[at].who = 0;
    return got;
}

static int32_t listed(moy_files_t *f, const uint8_t *path, size_t n, int32_t wrote) {
    if (wrote != 0) {
        return wrote;
    }
    if (!bset_has(&f->written, path, n)) {
        if (bset_add(&f->written, path, n) != 0) {
            return MOY_FILES_FAILED;
        }
        f->listed = 0;
    }
    return 0;
}

int32_t moy_files_write_end(moy_files_t *f, const uint8_t *path, size_t n, int32_t wrote) {
    f->writing -= f->writing != 0;
    return listed(f, path, n, wrote);
}

int32_t moy_files_write(moy_files_t *f, const uint8_t *path, size_t n,
                        const uint8_t *data, uint32_t len) {
    char part[FULL];
    int32_t r = ready(f, path, n, part, sizeof(part));
    return r != 0 ? r : listed(f, path, n, moy_files_write_bytes(part, data, len));
}

int32_t moy_files_erase(moy_files_t *f, const uint8_t *path, size_t n) {
    char k[3 * MOY_FILES_PATH + 1], base[FULL];
    if (!bset_has(&f->written, path, n)) {
        return -1;
    }
    size_t kn = moy_files_key(path, n, k, sizeof(k));
    forget(f);
    if (kn == 0 || join(base, sizeof(base), f->dir, k, kn, "") != 0
        || fs_remove(base) != 0) {
        return -1;
    }
    bset_del(&f->written, path, n);
    f->listed = 0;
    return 0;
}

// The cart folder's files, `rel` the bytes before each name, MOY_FILES_DEPTH
// folders deep at most.
static void walk(moy_files_t *f, const char *folder, const uint8_t *rel, size_t rn,
                 int depth) {
    bset_t names = { 0 }, dirs = { 0 };
    if (list_dir(folder, &names, &dirs) != 0) {
        bset_free(&names);
        bset_free(&dirs);
        return;
    }
    for (uint32_t i = 0; i < names.n; i++) {
        const uint8_t *e = names.v[i] + 2;
        size_t n = blen(names.v[i]);
        uint8_t r[FULL];
        if (rn + n + 1 > sizeof(r)) {
            continue;
        }
        memcpy(r, rel, rn);
        memcpy(r + rn, e, n);
        if (bset_has(&dirs, e, n)) {
            char sub[FULL];
            if (depth < MOY_FILES_DEPTH
                && join(sub, sizeof(sub), folder, (const char *)e, n, "") == 0) {
                r[rn + n] = '/';
                walk(f, sub, r, rn + n + 1, depth + 1);
            }
        } else {
            bset_add(&f->shipped, r, rn + n);
        }
    }
    bset_free(&names);
    bset_free(&dirs);
}

int32_t moy_files_name(moy_files_t *f, const uint8_t *prefix, size_t pn, uint32_t index,
                       uint8_t *dst, uint32_t cap) {
    if (!f->walked) {
        walk(f, f->cart, (const uint8_t *)"", 0, 0);
        for (int i = 0; i < CART_MOUNTS; i++) {
            const char *p = f->m[i].prefix;
            size_t pn = strlen(p);
            if (pn && p[pn - 1] == '/') {
                walk(f, f->m[i].dir, (const uint8_t *)p, pn, 0);
            } else if (pn) {
                bset_add(&f->shipped, (const uint8_t *)p, pn);
            }
        }
        f->walked = 1;
    }
    if (!f->listed) {
        bset_free(&f->names);
        for (uint32_t i = 0; i < f->shipped.n; i++) {
            bset_add(&f->names, f->shipped.v[i] + 2, blen(f->shipped.v[i]));
        }
        for (uint32_t i = 0; i < f->written.n; i++) {
            bset_add(&f->names, f->written.v[i] + 2, blen(f->written.v[i]));
        }
        f->listed = 1;
    }
    uint32_t i = bset_lower(&f->names, prefix, pn);
    if (i + index < i || i + index >= f->names.n) {
        return -1;
    }
    const uint8_t *e = f->names.v[i + index] + 2;
    size_t n = blen(f->names.v[i + index]);
    if (n < pn || memcmp(e, prefix, pn) != 0) {
        return -1;
    }
    memcpy(dst, e, n < cap ? n : cap);
    return (int32_t)n;
}
