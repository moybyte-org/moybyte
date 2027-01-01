// The settings store, the C twin (moy_settings.h has the contract).
//
// The rows are an array of {one allocation holding key then text, lengths}
// that grows by doubling. Lookup is a linear scan: system/settings has dozens of
// keys, and the scan touches the lengths first.

#include "moy_platform.h"

#include <string.h>

#include "moy_sb.h"
#include "moy_json.h"
#include "moy_settings.h"

typedef struct {
    char *buf;              // key_len bytes of key, then json_len of text
    uint32_t key_len;
    uint32_t json_len;
    uint32_t gen;           // the store's gen its last write reached (moy_settings_stamp)
} row_t;

struct moy_settings {
    const moy_htab_mem_t *mem;
    row_t *rows;
    uint32_t count;
    uint32_t cap;
    uint32_t dirty;         // changes since the store was last clean
    moy_settings_save_fn save;  // what writes the file, or NULL
    void *save_ctx;
    uint32_t gen;           // changes since the store was made (moy_settings_gen)
};

#define MAX_LEN 0x7fffffffu

// -- the lock (moy_settings.h, THE SETTINGS LOCK) -----------------------------

static moy_mutex_t s_mu = MOY_RMUTEX_INIT;

void moy_settings_lock(void) {
    moy_mutex_lock(&s_mu);
}

void moy_settings_unlock(void) {
    moy_mutex_unlock(&s_mu);
}

// The scanner is moy_json's: a row holds one value, a file one object.

int moy_settings_validate(const char *text, size_t len) {
    return moy_json_valid(text, len) == MOY_JSON_OK ? MOY_SETTINGS_OK
                                                    : MOY_SETTINGS_BADJSON;
}

// -- the rows ----------------------------------------------------------------

moy_settings_t *moy_settings_new(const moy_htab_mem_t *mem) {
    moy_settings_t *s = mem->alloc(sizeof(moy_settings_t));
    if (s != NULL) {
        s->mem = mem;
    }
    return s;
}

static void clear_rows(moy_settings_t *s) {
    for (uint32_t i = 0; i < s->count; i++) {
        s->mem->release(s->rows[i].buf,
                        (size_t)s->rows[i].key_len + s->rows[i].json_len);
    }
    if (s->rows != NULL) {
        s->mem->release(s->rows, (size_t)s->cap * sizeof(row_t));
    }
    s->rows = NULL;
    s->count = s->cap = 0u;
}

void moy_settings_saver(moy_settings_t *s, moy_settings_save_fn fn, void *ctx) {
    s->save = fn;
    s->save_ctx = ctx;
}

void *moy_settings_saver_ctx(const moy_settings_t *s) {
    return s->save_ctx;
}

static int flush(moy_settings_t *s) {
    if (s->dirty == 0u) {
        return 1;
    }
    if (s->save == NULL || !s->save(s->save_ctx)) {
        return 0;
    }
    s->dirty = 0u;
    return 1;
}

int moy_settings_flush(moy_settings_t *s) {
    moy_settings_lock();
    int clean = flush(s);
    moy_settings_unlock();
    return clean;
}

void moy_settings_free(moy_settings_t *s) {
    if (s == NULL) {
        return;
    }
    clear_rows(s);
    s->mem->release(s, sizeof(moy_settings_t));
}

static int find_row(const moy_settings_t *s, const char *key, size_t n) {
    for (uint32_t i = 0; i < s->count; i++) {
        if (s->rows[i].key_len == n && memcmp(s->rows[i].buf, key, n) == 0) {
            return (int)i;
        }
    }
    return -1;
}

static int reserve_row(moy_settings_t *s) {
    if (s->count < s->cap) {
        return MOY_SETTINGS_OK;
    }
    uint32_t cap = s->cap ? s->cap * 2u : 8u;
    row_t *rows = s->mem->alloc((size_t)cap * sizeof(row_t));
    if (rows == NULL) {
        return MOY_SETTINGS_NOMEM;
    }
    if (s->count) {
        memcpy(rows, s->rows, (size_t)s->count * sizeof(row_t));
    }
    if (s->rows != NULL) {
        s->mem->release(s->rows, (size_t)s->cap * sizeof(row_t));
    }
    s->rows = rows;
    s->cap = cap;
    return MOY_SETTINGS_OK;
}

// Take `buf` (key_len + json_len bytes, made by the caller) as the row of its
// key: in place when the key has one, last otherwise.
static int put_row(moy_settings_t *s, char *buf, uint32_t key_len,
                   uint32_t json_len) {
    int at = find_row(s, buf, key_len);
    if (at < 0) {
        if (reserve_row(s) != MOY_SETTINGS_OK) {
            s->mem->release(buf, (size_t)key_len + json_len);
            return MOY_SETTINGS_NOMEM;
        }
        at = (int)s->count++;
    } else {
        s->mem->release(s->rows[at].buf,
                        (size_t)s->rows[at].key_len + s->rows[at].json_len);
    }
    s->rows[at].buf = buf;
    s->rows[at].key_len = key_len;
    s->rows[at].json_len = json_len;
    s->rows[at].gen = s->gen + 1u;
    return MOY_SETTINGS_OK;
}

static char *make_buf(const moy_settings_t *s, size_t key_len,
                      size_t json_len) {
    if (key_len > MAX_LEN || json_len > MAX_LEN
        || key_len + json_len > MAX_LEN) {
        return NULL;
    }
    return s->mem->alloc(key_len + json_len ? key_len + json_len : 1u);
}

typedef struct {
    int rc;
    moy_settings_t *into;
    uint32_t seen;
} load_t;

static int load_row(void *ctx, const char *key, const char *key_end,
                    const char *val, const char *val_end) {
    load_t *l = ctx;
    size_t kn;
    if (moy_json_string(key, key_end, 1, NULL, &kn) == NULL || kn == 0u) {
        return MOY_SETTINGS_BADJSON;    // a lone surrogate, or an empty key
    }
    size_t jn = (size_t)(val_end - val);
    char *buf = make_buf(l->into, kn, jn);
    if (buf == NULL) {
        return MOY_SETTINGS_NOMEM;
    }
    moy_json_string(key, key_end, 1, buf, &kn);
    memcpy(buf + kn, val, jn);
    l->seen++;
    return put_row(l->into, buf, (uint32_t)kn, (uint32_t)jn);
}

static int settings_load(moy_settings_t *s, const char *text, size_t len,
                      uint32_t *rows) {
    moy_settings_t tmp = { s->mem, NULL, 0u, 0u, 0u, NULL, NULL, 0u };
    load_t l = { 0, &tmp, 0u };
    int rc = moy_json_object(text, len, load_row, &l);
    if (rc != MOY_SETTINGS_OK) {
        clear_rows(&tmp);
        return rc;
    }
    clear_rows(s);
    s->rows = tmp.rows;
    s->count = tmp.count;
    s->cap = tmp.cap;
    s->dirty = 0u;
    s->gen++;
    for (uint32_t i = 0; i < s->count; i++) {
        s->rows[i].gen = s->gen;
    }
    *rows = s->count;
    return MOY_SETTINGS_OK;
}

int moy_settings_get(const moy_settings_t *s, const char *key, size_t key_len,
                     const char **json, size_t *json_len) {
    int at = find_row(s, key, key_len);
    if (at < 0) {
        return 0;
    }
    *json = s->rows[at].buf + s->rows[at].key_len;
    *json_len = s->rows[at].json_len;
    return 1;
}

static int settings_set(moy_settings_t *s, const char *key, size_t key_len,
                     const char *json, size_t json_len) {
    if (key_len == 0u) {
        return MOY_SETTINGS_BADKEY;
    }
    if (moy_settings_validate(json, json_len) != MOY_SETTINGS_OK) {
        return MOY_SETTINGS_BADJSON;
    }
    char *buf = make_buf(s, key_len, json_len);
    if (buf == NULL) {
        return MOY_SETTINGS_NOMEM;
    }
    memcpy(buf, key, key_len);
    memcpy(buf + key_len, json, json_len);
    int rc = put_row(s, buf, (uint32_t)key_len, (uint32_t)json_len);
    if (rc == MOY_SETTINGS_OK) {
        s->dirty++;
        s->gen++;
    }
    return rc;
}

static int settings_delete(moy_settings_t *s, const char *key, size_t key_len) {
    int at = find_row(s, key, key_len);
    if (at < 0) {
        return 0;
    }
    s->mem->release(s->rows[at].buf,
                    (size_t)s->rows[at].key_len + s->rows[at].json_len);
    memmove(&s->rows[at], &s->rows[at + 1],
            (size_t)(s->count - (uint32_t)at - 1u) * sizeof(row_t));
    s->count--;
    memset(&s->rows[s->count], 0, sizeof(row_t));
    s->dirty++;
    s->gen++;
    return 1;
}

uint32_t moy_settings_gen(const moy_settings_t *s) {
    return s->gen;
}

uint32_t moy_settings_stamp(const moy_settings_t *s, const char *key, size_t key_len) {
    moy_settings_lock();
    int at = find_row(s, key, key_len);
    uint32_t g = at < 0 ? 0u : s->rows[at].gen;
    moy_settings_unlock();
    return g;
}

uint32_t moy_settings_dirty(const moy_settings_t *s) {
    return s->dirty;
}

void moy_settings_unlanded(moy_settings_t *s) {
    moy_settings_lock();
    s->dirty++;
    moy_settings_unlock();
}

void moy_settings_clean(moy_settings_t *s) {
    s->dirty = 0u;
}

uint32_t moy_settings_count(const moy_settings_t *s) {
    return s->count;
}

int moy_settings_at(const moy_settings_t *s, uint32_t i, const char **key,
                    size_t *key_len, const char **json, size_t *json_len) {
    if (i >= s->count) {
        return 0;
    }
    *key = s->rows[i].buf;
    *key_len = s->rows[i].key_len;
    *json = s->rows[i].buf + s->rows[i].key_len;
    *json_len = s->rows[i].json_len;
    return 1;
}

// -- the file ----------------------------------------------------------------

static void put_key(moy_sb_t *k, const char *p, size_t n) {
    static const char hex[] = "0123456789abcdef";
    moy_sb_put(k, "\"", 1);
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)p[i];
        const char *esc = NULL;
        switch (c) {
            case '"': esc = "\\\""; break;
            case '\\': esc = "\\\\"; break;
            case '\b': esc = "\\b"; break;
            case '\f': esc = "\\f"; break;
            case '\n': esc = "\\n"; break;
            case '\r': esc = "\\r"; break;
            case '\t': esc = "\\t"; break;
            default: break;
        }
        if (esc != NULL) {
            moy_sb_put(k, esc, 2);
        } else if (c < 0x20u) {
            char u[6] = { '\\', 'u', '0', '0', hex[c >> 4], hex[c & 15u] };
            moy_sb_put(k, u, 6);
        } else {
            moy_sb_put(k, p + i, 1);
        }
    }
    moy_sb_put(k, "\"", 1);
}

size_t moy_settings_dump(const moy_settings_t *s, char *out, size_t cap) {
    moy_sb_t k = moy_sb_fixed(out, cap);
    moy_sb_put(&k, "{", 1);
    for (uint32_t i = 0; i < s->count; i++) {
        if (i) {
            moy_sb_put(&k, ", ", 2);
        }
        put_key(&k, s->rows[i].buf, s->rows[i].key_len);
        moy_sb_put(&k, ": ", 2);
        moy_sb_put(&k, s->rows[i].buf + s->rows[i].key_len, s->rows[i].json_len);
    }
    moy_sb_put(&k, "}", 1);
    return k.n;
}

// -- the settings file ---------------------------------------------------------

static int is_blank(char c) {
    return c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == '\v' || c == '\f';
}

int moy_settings_key_ok(const char *key, size_t len) {
    if (len == 0u || key[0] == '#') {
        return 0;
    }
    for (size_t i = 0; i < len; i++) {
        char c = key[i];
        if (c == ' ' || c == '\t' || c == '=' || c == '\r' || c == '\n') {
            return 0;
        }
    }
    return 1;
}

static void trim(const char **p, const char **e) {
    while (*p < *e && is_blank(**p)) {
        (*p)++;
    }
    while (*e > *p && is_blank((*e)[-1])) {
        (*e)--;
    }
}

static int settings_load_file(moy_settings_t *s, const char *text, size_t len,
                           uint32_t *rows, uint32_t *passed) {
    moy_settings_t tmp = { s->mem, NULL, 0u, 0u, 0u, NULL, NULL, 0u };
    uint32_t bad = 0u;
    const char *at = text, *end = text + len;
    while (at < end) {
        const char *nl = memchr(at, '\n', (size_t)(end - at));
        const char *le = nl != NULL ? nl : end;
        const char *lp = at;
        at = nl != NULL ? nl + 1 : end;
        trim(&lp, &le);
        if (lp == le || *lp == '#') {
            continue;
        }
        const char *eq = memchr(lp, '=', (size_t)(le - lp));
        if (eq == NULL) {
            bad++;
            continue;
        }
        const char *kp = lp, *ke = eq, *vp = eq + 1, *ve = le;
        trim(&kp, &ke);
        trim(&vp, &ve);
        size_t kn = (size_t)(ke - kp), jn = (size_t)(ve - vp);
        if (!moy_settings_key_ok(kp, kn)
            || moy_settings_validate(vp, jn) != MOY_SETTINGS_OK) {
            bad++;
            continue;
        }
        char *buf = make_buf(&tmp, kn, jn);
        if (buf == NULL || (memcpy(buf, kp, kn), memcpy(buf + kn, vp, jn),
                            put_row(&tmp, buf, (uint32_t)kn, (uint32_t)jn))
                               != MOY_SETTINGS_OK) {
            clear_rows(&tmp);
            return MOY_SETTINGS_NOMEM;
        }
    }
    clear_rows(s);
    s->rows = tmp.rows;
    s->count = tmp.count;
    s->cap = tmp.cap;
    s->dirty = 0u;
    s->gen++;
    for (uint32_t i = 0; i < s->count; i++) {
        s->rows[i].gen = s->gen;
    }
    *rows = s->count;
    if (passed != NULL) {
        *passed = bad;
    }
    return MOY_SETTINGS_OK;
}

// a's key before b's, by bytes, a shorter key first where one is the other's start
static int key_before(const row_t *a, const row_t *b) {
    size_t n = a->key_len < b->key_len ? a->key_len : b->key_len;
    int c = memcmp(a->buf, b->buf, n);
    return c < 0 || (c == 0 && a->key_len < b->key_len);
}

size_t moy_settings_file(const moy_settings_t *s, char *out, size_t cap) {
    moy_sb_t k = moy_sb_fixed(out, cap);
    // The rows in key order with no index to allocate: each pass writes the
    // least key after the last one written (a settings file holds dozens).
    const row_t *last = NULL;
    for (;;) {
        const row_t *next = NULL;
        for (uint32_t i = 0; i < s->count; i++) {
            const row_t *r = &s->rows[i];
            if ((last == NULL || key_before(last, r)) && (next == NULL || key_before(r, next))) {
                next = r;
            }
        }
        if (next == NULL) {
            return k.n;
        }
        last = next;
        if (moy_settings_key_ok(next->buf, next->key_len)) {
            moy_sb_put(&k, next->buf, next->key_len);
            moy_sb_put(&k, " = ", 3);
            const char *v = next->buf + next->key_len;
            for (uint32_t i = 0; i < next->json_len; i++) {
                moy_sb_put(&k, (v[i] == '\n' || v[i] == '\r') ? " " : v + i, 1);
            }
            moy_sb_put(&k, "\n", 1);
        }
    }
}

// -- every write under the settings lock --------------------------------------

int moy_settings_load(moy_settings_t *s, const char *text, size_t len, uint32_t *rows) {
    moy_settings_lock();
    int r = settings_load(s, text, len, rows);
    moy_settings_unlock();
    return r;
}

int moy_settings_set(moy_settings_t *s, const char *key, size_t key_len, const char *json, size_t json_len) {
    moy_settings_lock();
    int r = settings_set(s, key, key_len, json, json_len);
    moy_settings_unlock();
    return r;
}

int moy_settings_delete(moy_settings_t *s, const char *key, size_t key_len) {
    moy_settings_lock();
    int r = settings_delete(s, key, key_len);
    moy_settings_unlock();
    return r;
}

int moy_settings_load_file(moy_settings_t *s, const char *text, size_t len, uint32_t *rows, uint32_t *passed) {
    moy_settings_lock();
    int r = settings_load_file(s, text, len, rows, passed);
    moy_settings_unlock();
    return r;
}

// -- an app's service (moy_settings.h, AN APP'S SERVICE) ------------------------

// The array `j` without the strings that say `name`, as json.dumps writes it,
// into `out` up to `cap` (moy_json_canon's length); `*had` says one did.
static size_t array_without(const char *j, const char *je, const char *name, char *out,
                            size_t cap, int *had) {
    moy_json_iter_t it;
    const char *v, *ve;
    size_t n = 1;
    *had = 0;
    if (cap > 0u) {
        out[0] = '[';
    }
    moy_json_iter(&it, j, je);
    while (moy_json_next(&it, NULL, NULL, &v, &ve)) {
        if (*v == '"' && moy_json_str_is(v, ve, name, strlen(name))) {
            *had = 1;
            continue;
        }
        for (const char *sep = n > 1u ? ", " : ""; *sep; sep++, n++) {
            if (n < cap) {
                out[n] = *sep;
            }
        }
        size_t w = moy_json_canon(v, ve, n < cap ? out + n : NULL, n < cap ? cap - n : 0u);
        if (w == MOY_JSON_DEEP) {
            return w;
        }
        n += w;
    }
    if (n < cap) {
        out[n] = ']';
    }
    return it.bad ? MOY_JSON_DEEP : n + 1u;
}

int moy_settings_without(moy_settings_t *s, const char *key, const char *name, int keep) {
    const char *j, *v, *ve;
    size_t jn, n = 0, kn = strlen(key);
    int had = 0, rc = 0;
    moy_settings_lock();
    if (!moy_settings_get(s, key, kn, &j, &jn)) {
        moy_settings_unlock();
        return 0;
    }
    int list = *j == '[';
    if (list) {
        n = array_without(j, j + jn, name, NULL, 0, &had);
    } else if (*j == '{' && moy_json_get(j, j + jn, name, &v, &ve)) {
        had = 1;
        n = moy_json_canon_set(j, j + jn, name, NULL, NULL, 0);
    }
    if (had && n == 2u && !keep) {
        rc = settings_delete(s, key, kn);
    } else if (had) {
        char *text = n == MOY_JSON_DEEP ? NULL : s->mem->alloc(n);
        rc = -1;
        if (text != NULL) {
            if (list) {
                array_without(j, j + jn, name, text, n, &had);
            } else {
                moy_json_canon_set(j, j + jn, name, NULL, text, n);
            }
            rc = settings_set(s, key, kn, text, n) == MOY_SETTINGS_OK ? 1 : -1;
            s->mem->release(text, n);
        }
    }
    moy_settings_unlock();
    return rc;
}

int moy_settings_forget_service(moy_settings_t *s, const char *name, int consent) {
    static const char *const ROWS[] = { "service_run", "service_restart", "service_need",
                                        "autorun_guard", "autorun_off" };
    char guard[8 + 24] = "service:";
    size_t n = strlen(name);
    memcpy(guard + 8, name, n < 23u ? n : 23u);         // MOY_CRASH_ID_LEN, its end included
    int changed = consent ? moy_settings_without(s, "consent", name, 1) : 0;
    if (changed < 0) {
        return changed;
    }
    for (size_t i = 0; i < sizeof ROWS / sizeof ROWS[0]; i++) {
        int rc = moy_settings_without(s, ROWS[i], i < 3u ? name : guard, 0);
        if (rc < 0) {
            return rc;
        }
        changed |= rc;
    }
    return changed;
}

// -- the apps' prefs (moy_settings.h, THE APPS' PREFS) -----------------------

typedef struct {
    moy_prefs_t *table;
    moy_settings_t *rows;
    uint32_t *base;         // THE MERGE's base: a key's hash, its text's, a row each
    uint32_t nbase;         // rows in it; UINT32_MAX: no base
    uint8_t n;
    char ns[MOY_PREFS_NS_MAX + 1u];
} prefs_ns_t;

struct moy_prefs {
    const moy_htab_mem_t *mem;
    prefs_ns_t **v;         // each its own allocation: a store's saver holds it
    uint32_t count, cap;
    uint32_t made;          // stores made, which a gen counts too
    moy_prefs_save_fn save;
    void *save_ctx;
};

moy_prefs_t *moy_prefs_new(const moy_htab_mem_t *mem) {
    moy_prefs_t *p = mem->alloc(sizeof(moy_prefs_t));
    if (p != NULL) {
        p->mem = mem;
    }
    return p;
}

void moy_prefs_free(moy_prefs_t *p) {
    if (p == NULL) {
        return;
    }
    for (uint32_t i = 0; i < p->count; i++) {
        moy_settings_free(p->v[i]->rows);
        if (p->v[i]->base != NULL) {
            p->mem->release(p->v[i]->base, (size_t)p->v[i]->nbase * 2u * sizeof(uint32_t));
        }
        p->mem->release(p->v[i], sizeof(prefs_ns_t));
    }
    if (p->v != NULL) {
        p->mem->release(p->v, (size_t)p->cap * sizeof(prefs_ns_t *));
    }
    p->mem->release(p, sizeof(moy_prefs_t));
}

static int prefs_thunk(void *ctx) {
    prefs_ns_t *e = ctx;
    moy_prefs_t *p = e->table;
    return p->save != NULL && p->save(p->save_ctx, e->ns, e->n, e->rows);
}

moy_settings_t *moy_prefs_rows(moy_prefs_t *p, const char *ns, size_t n, int make) {
    if (n == 0u || n > MOY_PREFS_NS_MAX) {
        return NULL;
    }
    moy_settings_t *got = NULL;
    moy_settings_lock();
    for (uint32_t i = 0; i < p->count; i++) {
        if (p->v[i]->n == n && memcmp(p->v[i]->ns, ns, n) == 0) {
            got = p->v[i]->rows;
            break;
        }
    }
    if (got == NULL && make) {
        if (p->count == p->cap) {
            uint32_t cap = p->cap ? p->cap * 2u : 8u;
            prefs_ns_t **v = p->mem->alloc((size_t)cap * sizeof(prefs_ns_t *));
            if (v == NULL) {
                moy_settings_unlock();
                return NULL;
            }
            if (p->v != NULL) {
                memcpy(v, p->v, (size_t)p->count * sizeof(prefs_ns_t *));
                p->mem->release(p->v, (size_t)p->cap * sizeof(prefs_ns_t *));
            }
            p->v = v;
            p->cap = cap;
        }
        prefs_ns_t *e = p->mem->alloc(sizeof(prefs_ns_t));
        moy_settings_t *rows = e != NULL ? moy_settings_new(p->mem) : NULL;
        if (rows == NULL) {
            if (e != NULL) {
                p->mem->release(e, sizeof(prefs_ns_t));
            }
            moy_settings_unlock();
            return NULL;
        }
        e->table = p;
        e->rows = rows;
        e->base = NULL;
        e->nbase = UINT32_MAX;
        e->n = (uint8_t)n;
        memcpy(e->ns, ns, n);
        moy_settings_saver(rows, prefs_thunk, e);
        p->v[p->count++] = e;
        p->made++;
        got = rows;
    }
    moy_settings_unlock();
    return got;
}

static prefs_ns_t *prefs_entry(moy_prefs_t *p, const char *ns, size_t n) {
    moy_settings_t *rows = moy_prefs_rows(p, ns, n, 1);
    for (uint32_t i = 0; rows != NULL && i < p->count; i++) {
        if (p->v[i]->rows == rows) {
            return p->v[i];
        }
    }
    return NULL;
}

static uint32_t fnv(const char *s, size_t n) {
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < n; i++) {
        h = (h ^ (uint8_t)s[i]) * 16777619u;
    }
    return h;
}

// The rows of `text` (THE SETTINGS FILE) in a store of their own, or NULL.
static moy_settings_t *prefs_parse(moy_prefs_t *p, const char *text, size_t len) {
    moy_settings_t *t = moy_settings_new(p->mem);
    uint32_t rows, passed;
    if (t != NULL && moy_settings_load_file(t, text, len, &rows, &passed) != MOY_SETTINGS_OK) {
        moy_settings_free(t);
        t = NULL;
    }
    return t;
}

// `e`'s base: `t`'s rows. 0 with no memory, the base then gone.
static int prefs_base(prefs_ns_t *e, const moy_settings_t *t) {
    moy_prefs_t *p = e->table;
    if (e->base != NULL) {
        p->mem->release(e->base, (size_t)e->nbase * 2u * sizeof(uint32_t));
    }
    e->base = NULL;
    e->nbase = UINT32_MAX;
    uint32_t *b = t->count ? p->mem->alloc((size_t)t->count * 2u * sizeof(uint32_t)) : NULL;
    if (t->count && b == NULL) {
        return 0;
    }
    const char *k, *j;
    size_t kn, jn;
    for (uint32_t i = 0; moy_settings_at(t, i, &k, &kn, &j, &jn); i++) {
        b[2u * i] = fnv(k, kn);
        b[2u * i + 1u] = fnv(j, jn);
    }
    e->base = b;
    e->nbase = t->count;
    return 1;
}

// The base's text hash for key hash `kh`, else 0 with none.
static int base_of(const prefs_ns_t *e, uint32_t kh, uint32_t *vh) {
    for (uint32_t i = 0; i < e->nbase; i++) {
        if (e->base[2u * i] == kh) {
            *vh = e->base[2u * i + 1u];
            return 1;
        }
    }
    return 0;
}

int moy_prefs_agree(moy_prefs_t *p, const char *ns, size_t n, const char *text, size_t len) {
    moy_settings_lock();
    prefs_ns_t *e = prefs_entry(p, ns, n);
    moy_settings_t *t = e != NULL ? prefs_parse(p, text, len) : NULL;
    int ok = t != NULL && prefs_base(e, t);
    moy_settings_free(t);
    moy_settings_unlock();
    return ok;
}

int moy_prefs_merge(moy_prefs_t *p, const char *ns, size_t n, const char *text, size_t len) {
    moy_settings_lock();
    prefs_ns_t *e = prefs_entry(p, ns, n);
    moy_settings_t *t = e != NULL ? prefs_parse(p, text, len) : NULL;
    if (t == NULL) {
        moy_settings_unlock();
        return 0;
    }
    int ok = 1;
    const char *k, *j;
    size_t kn, jn;
    for (uint32_t i = 0; moy_settings_at(t, i, &k, &kn, &j, &jn); i++) {
        uint32_t vh;
        if (e->nbase != UINT32_MAX && base_of(e, fnv(k, kn), &vh) && vh == fnv(j, jn)) {
            continue;                   // the other end left it: this end's stands
        }
        ok &= moy_settings_set(e->rows, k, kn, j, jn) == MOY_SETTINGS_OK;
    }
    for (uint32_t i = 0; e->nbase != UINT32_MAX && i < e->rows->count;) {
        const row_t *r = &e->rows->rows[i];
        uint32_t vh, kh = fnv(r->buf, r->key_len);
        const char *j2;
        size_t jn2;
        if (base_of(e, kh, &vh) && !moy_settings_get(t, r->buf, r->key_len, &j2, &jn2)) {
            moy_settings_delete(e->rows, r->buf, r->key_len);  // the other end took it away
            continue;
        }
        i++;
    }
    ok &= prefs_base(e, t);
    e->rows->dirty++;                   // the file holds the other end's text: write the merge
    moy_settings_free(t);
    moy_settings_unlock();
    return ok;
}

uint32_t moy_prefs_count(const moy_prefs_t *p) {
    return p->count;
}

int moy_prefs_at(const moy_prefs_t *p, uint32_t i, const char **ns, size_t *n,
                 moy_settings_t **rows) {
    if (i >= p->count) {
        return 0;
    }
    *ns = p->v[i]->ns;
    *n = p->v[i]->n;
    *rows = p->v[i]->rows;
    return 1;
}

void moy_prefs_clear(moy_prefs_t *p) {
    moy_settings_lock();
    for (uint32_t i = 0; i < p->count; i++) {
        uint32_t rows;
        moy_settings_load(p->v[i]->rows, "{}", 2, &rows);
    }
    moy_settings_unlock();
}

void moy_prefs_saver(moy_prefs_t *p, moy_prefs_save_fn fn, void *ctx) {
    p->save = fn;
    p->save_ctx = ctx;
}

void *moy_prefs_saver_ctx(const moy_prefs_t *p) {
    return p->save_ctx;
}

int moy_prefs_flush(moy_prefs_t *p) {
    int clean = 1;
    moy_settings_lock();
    for (uint32_t i = 0; i < p->count; i++) {
        clean &= flush(p->v[i]->rows);
    }
    moy_settings_unlock();
    return clean;
}

uint32_t moy_prefs_gen(const moy_prefs_t *p) {
    uint32_t g = p->made;
    moy_settings_lock();
    for (uint32_t i = 0; i < p->count; i++) {
        g += p->v[i]->rows->gen;
    }
    moy_settings_unlock();
    return g;
}
