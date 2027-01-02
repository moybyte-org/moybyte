// The journal (moy_journal.h has the contract; runtime/carts/moy_journal.py's
// header documents the format).

#include "moy_cold.h"
#include <stdio.h>
#include <string.h>

#include "moy_sb.h"
#include "moy_arena.h"
#include "moy_journal.h"
#include "moy_json.h"

// What a builder here grows in: the store's call scratch.
static const moy_htab_mem_t STORE_MEM = { moy_store_alloc, moy_store_free };

#define JDIR "journal"
#define LOG "journal.jsonl"
#define CURSOR "cursor.json"
#define SNAPS "s"

static uint32_t s_gen;             // moy_journal_gen

uint32_t moy_journal_gen(void) {
    return s_gen;
}

#define MARK "open.json"         // THE MARK
#define BLOCKS "blocks.json"

enum { K_SNAP, K_ABSENT, K_HELD, K_INFO };      // moy_journal.h, THE ENTRIES
#define INFO "manifest.json"
#define LEVELS "scenes"
static const char *const INFO_KEYS[] = { "title", "author" };
static const char *const LIST_KEYS[] = { "moybyte", "assets", "scenes" };

typedef struct {
    int64_t seq, step;
    const char *file;
    size_t file_n;
    int kind;
    const char *snap;           // K_SNAP's and K_HELD's file under the journal
    const char *info, *info_e;  // K_INFO's object
    const char *note, *note_e;  // the step's note, NULL for none
    int has_len, has_crc, has_grad, stamped, moved;     // moved: `step` is not the line's
    int64_t len, crc, grad;
    const char *line;           // the line's object, scanned; NULL: dropped
    const char *line_e;
} jent_t;

typedef struct {
    const char *file;
    size_t file_n;
    int64_t seq;
} cur_t;

typedef struct {
    moy_arena_t a;
    const char *cart;
    char *jdir, *log, *cur, *sdir;
    jent_t *e;
    size_t n, cap;
    int64_t top;                // the highest seq there was, a cut entry's too
    cur_t *c;
    size_t nc, capc;
    int torn;                   // the log ends in a line the power cut
    int cur_there;              // the positions have a file (or may)
    // The entries of one save (moy_journal_save) go to the log in one write, and
    // the positions after it: `hold` till flush().
    int hold, cur_due;
    moy_sb_t tail;
} jr_t;

// -- small things -----------------------------------------------------------------

static const char *i64(int64_t v, char *buf) {
    char *p = buf + 23;
    uint64_t u = v < 0 ? (uint64_t)0 - (uint64_t)v : (uint64_t)v;
    *p = 0;
    do {
        *--p = (char)('0' + u % 10u);
        u /= 10u;
    } while (u);
    if (v < 0) {
        *--p = '-';
    }
    return p;
}

static int same_name(const char *a, size_t an, const char *b, size_t bn) {
    return an == bn && memcmp(a, b, an) == 0;
}

// 1 for the manifest's title and author, 2 for its list of scenes, else 0.
static int of_manifest(const char *f, size_t fn) {
    return same_name(f, fn, INFO, sizeof INFO - 1u) ? 1
           : same_name(f, fn, LEVELS, sizeof LEVELS - 1u) ? 2 : 0;
}

static int in_files(const char *f, size_t fn, const char *const *files,
                    size_t nfiles) {
    if (files == NULL) {
        return 1;
    }
    for (size_t i = 0; i < nfiles; i++) {
        if (same_name(f, fn, files[i], strlen(files[i]))) {
            return 1;
        }
    }
    return 0;
}

static int jr_open(jr_t *j, const char *cart) {
    memset(j, 0, sizeof *j);
    j->cart = cart;
    j->jdir = moy_arena_join(&j->a, cart, JDIR);
    if (j->jdir == NULL) {
        return MOY_ENOMEM;
    }
    j->log = moy_arena_join(&j->a, j->jdir, LOG);
    j->cur = moy_arena_join(&j->a, j->jdir, CURSOR);
    j->sdir = moy_arena_join(&j->a, j->jdir, SNAPS);
    return j->a.failed ? MOY_ENOMEM : 0;
}

// -- reading -----------------------------------------------------------------------

static int add_entry(jr_t *j, const jent_t *e) {
    if (j->n == j->cap) {
        size_t cap = j->cap ? j->cap * 2u : 32u;
        jent_t *ne = moy_arena_alloc(&j->a, cap * sizeof(jent_t));
        if (ne == NULL) {
            return MOY_ENOMEM;
        }
        if (j->n) {
            memcpy(ne, j->e, j->n * sizeof(jent_t));
        }
        j->e = ne;
        j->cap = cap;
    }
    // ascending by seq, a tie after its equals (Python's sort is stable)
    size_t k = j->n;
    while (k > 0 && j->e[k - 1u].seq > e->seq) {
        j->e[k] = j->e[k - 1u];
        k--;
    }
    j->e[k] = *e;
    j->n++;
    if (e->seq > j->top) {
        j->top = e->seq;
    }
    return 0;
}

// `_journal_load_entries`: every line that reads as an entry, by seq.
static int load_entries(jr_t *j) {
    moy_buf_t b;
    if (moy_fs_read(j->log, NULL, &b) != 0) {     // heals a rewrite the power cut
        return 0;
    }
    char *t = moy_arena_dup(&j->a, b.p, b.n);
    size_t n = b.n;
    moy_buf_free(&b);
    if (t == NULL) {
        return MOY_ENOMEM;
    }
    j->torn = n != 0 && t[n - 1u] != '\n';
    const char *p = t, *end = t + n;
    while (p < end) {
        const char *nl = memchr(p, '\n', (size_t)(end - p));
        const char *le = nl != NULL ? nl : end;
        const char *s = moy_json_ws(p, le);
        const char *e = s < le ? moy_json_value(s, le, 1u) : NULL;
        p = nl != NULL ? nl + 1 : end;
        if (e == NULL || moy_json_ws(e, le) != le || *s != '{') {
            continue;                   // torn or corrupt: dropped, the rest kept
        }
        jent_t ent;
        memset(&ent, 0, sizeof ent);
        const char *x, *xe;
        if (!moy_json_get(s, e, "seq", &x, &xe) || moy_json_kind(x, xe) != MOY_JSON_INT
            || moy_json_int(x, xe, &ent.seq) != 1) {
            continue;
        }
        if (!moy_json_get(s, e, "file", &x, &xe) || *x != '"') {
            continue;
        }
        char *f = moy_arena_alloc(&j->a, moy_json_strlen(x, xe) + 1u);
        if (f == NULL) {
            return MOY_ENOMEM;
        }
        ent.file_n = moy_json_str(x, xe, f);
        f[ent.file_n] = 0;
        ent.file = f;
        int info = of_manifest(ent.file, ent.file_n);
        if (moy_json_get(s, e, "info", &x, &xe) && *x == (info == 2 ? '[' : '{')) {
            ent.kind = K_INFO;
            ent.info = x;
            ent.info_e = xe;
        } else if (moy_json_get(s, e, "absent", &x, &xe) && moy_json_truthy(x, xe)) {
            ent.kind = K_ABSENT;
        } else if ((moy_json_get(s, e, "held", &x, &xe) && *x == '"' && (ent.kind = K_HELD))
                   || (moy_json_get(s, e, "snap", &x, &xe) && *x == '"')) {
            char *sn = moy_arena_alloc(&j->a, moy_json_strlen(x, xe) + 1u);
            if (sn == NULL) {
                return MOY_ENOMEM;
            }
            sn[moy_json_str(x, xe, sn)] = 0;
            ent.snap = sn;
        } else {
            continue;
        }
        if ((info != 0) != (ent.kind == K_INFO)) {
            continue;                   // a manifest is never put back whole
        }
        if (!moy_json_get(s, e, "step", &x, &xe) || moy_json_int(x, xe, &ent.step) != 1) {
            ent.step = ent.seq;
        }
        if (moy_json_get(s, e, "note", &x, &xe)) {
            ent.note = x;
            ent.note_e = xe;
        }
        ent.has_len = moy_json_get(s, e, "len", &x, &xe) && *x != 'n';
        if (ent.has_len && moy_json_int(x, xe, &ent.len) != 1) {
            ent.len = -1;               // a len int() cannot read matches nothing
        }
        ent.has_crc = moy_json_get(s, e, "crc", &x, &xe) && *x != 'n';
        if (ent.has_crc && moy_json_int(x, xe, &ent.crc) != 1) {
            ent.crc = -1;
        }
        ent.stamped = moy_json_get(s, e, "stamped", &x, &xe) && moy_json_truthy(x, xe);
        ent.has_grad = moy_json_get(s, e, "grad", &x, &xe);
        if (ent.has_grad && moy_json_int(x, xe, &ent.grad) != 1) {
            ent.has_grad = 0;
        }
        ent.line = s;
        ent.line_e = e;
        int rc = add_entry(j, &ent);
        if (rc != 0) {
            return rc;
        }
    }
    return 0;
}

static cur_t *cursor_of(jr_t *j, const char *f, size_t fn) {
    for (size_t i = 0; i < j->nc; i++) {
        if (same_name(j->c[i].file, j->c[i].file_n, f, fn)) {
            return &j->c[i];
        }
    }
    return NULL;
}

static int read_manifest(jr_t *j, const char **s, const char **e);

static int cursor_put(jr_t *j, const char *f, size_t fn, int64_t seq) {
    cur_t *c = cursor_of(j, f, fn);
    if (c != NULL) {
        c->seq = seq;
        return 0;
    }
    if (j->nc == j->capc) {
        size_t cap = j->capc ? j->capc * 2u : 8u;
        cur_t *nc = moy_arena_alloc(&j->a, cap * sizeof(cur_t));
        if (nc == NULL) {
            return MOY_ENOMEM;
        }
        if (j->nc) {
            memcpy(nc, j->c, j->nc * sizeof(cur_t));
        }
        j->c = nc;
        j->capc = cap;
    }
    j->c[j->nc++] = (cur_t){ f, fn, seq };
    return 0;
}

// The newest seq of each file, in the order the files first appear.
static int newest(jr_t *j) {
    j->nc = 0;
    for (size_t i = 0; i < j->n; i++) {
        int rc = cursor_put(j, j->e[i].file, j->e[i].file_n, j->e[i].seq);
        if (rc != 0) {
            return rc;
        }
    }
    return 0;
}

// `_journal_cursors`: the newest of each file, where cursor.json's map says
// otherwise for a file the journal has.
static int load_cursors(jr_t *j) {
    int rc = newest(j);
    if (rc != 0) {
        return rc;
    }
    moy_buf_t b;
    rc = moy_fs_read(j->cur, NULL, &b);
    j->cur_there = rc != MOY_ENOENT;
    if (rc != 0) {
        return 0;
    }
    char *t = moy_arena_dup(&j->a, b.p, b.n);
    size_t n = b.n;
    moy_buf_free(&b);
    if (t == NULL) {
        return MOY_ENOMEM;
    }
    const char *s = moy_json_ws(t, t + n);
    const char *e = moy_json_value(s, t + n, 1u);
    const char *m, *me;
    if (e == NULL || moy_json_ws(e, t + n) != t + n || *s != '{'
        || !moy_json_get(s, e, "cursors", &m, &me) || *m != '{') {
        return 0;
    }
    moy_json_iter_t it;
    const char *k, *ke, *v, *ve;
    moy_json_iter(&it, m, me);
    while (moy_json_next(&it, &k, &ke, &v, &ve)) {
        for (size_t i = 0; i < j->nc; i++) {
            int64_t sv;
            if (moy_json_str_is(k, ke, j->c[i].file, j->c[i].file_n)
                && moy_json_int(v, ve, &sv) == 1) {
                j->c[i].seq = sv;
            }
        }
    }
    return 0;
}

static int64_t total_len(const jr_t *j) {
    int64_t t = 0;
    for (size_t i = 0; i < j->n; i++) {
        const jent_t *e = &j->e[i];
        if (e->line != NULL && e->kind == K_SNAP && e->has_len && e->len > 0) {
            t += e->len;
        }
    }
    return t;
}

// -- writing -----------------------------------------------------------------------

static void sb_quote(moy_sb_t *b, const char *s, size_t n) {
    size_t k = moy_json_quote(s, n, NULL, 0);
    char *t = moy_store_alloc(k + 1u);
    if (t == NULL) {
        b->failed = 1;
        return;
    }
    moy_json_quote(s, n, t, k);
    moy_sb_put(b, t, k);
    moy_store_free(t, k + 1u);
}

static void sb_canon(moy_sb_t *b, const char *v, const char *ve) {
    size_t k = moy_json_canon(v, ve, NULL, 0);
    char *t = k == MOY_JSON_DEEP ? NULL : moy_store_alloc(k + 1u);
    if (t == NULL) {
        b->failed = 1;
        return;
    }
    moy_json_canon(v, ve, t, k);
    moy_sb_put(b, t, k);
    moy_store_free(t, k + 1u);
}

// `_journal_write_cursors`: the map published, or removed when it says what
// an absent one says (every file at its newest entry).
static int write_cursors(jr_t *j) {
    s_gen++;
    if (j->hold) {
        j->cur_due = 1;
        return 0;
    }
    int def = 1;
    int64_t top = 0;
    for (size_t i = 0; i < j->nc; i++) {
        int64_t nw = -1;
        for (size_t k = 0; k < j->n; k++) {
            if (same_name(j->e[k].file, j->e[k].file_n, j->c[i].file, j->c[i].file_n)) {
                nw = j->e[k].seq;
            }
        }
        if (nw != j->c[i].seq) {
            def = 0;
        }
        if (j->c[i].seq > top) {
            top = j->c[i].seq;
        }
    }
    for (size_t k = 0; k < j->n && def; k++) {
        if (cursor_of(j, j->e[k].file, j->e[k].file_n) == NULL) {
            def = 0;
        }
    }
    if (def) {
        if (j->cur_there) {
            moy_fs_remove(j->cur);
            moy_fs_forget_bak(j->cur);
        }
        j->cur_there = 0;
        return 0;
    }
    j->cur_there = 1;
    moy_sb_t b = moy_sb_grown(&STORE_MEM);
    char num[24];
    moy_sb_str(&b, "{\"cursors\": {");
    for (size_t i = 0; i < j->nc; i++) {
        if (i) {
            moy_sb_str(&b, ", ");
        }
        sb_quote(&b, j->c[i].file, j->c[i].file_n);
        moy_sb_str(&b, ": ");
        moy_sb_str(&b, i64(j->c[i].seq, num));
    }
    moy_sb_str(&b, "}, \"seq\": ");
    moy_sb_str(&b, i64(top, num));
    moy_sb_str(&b, "}");
    int rc = b.failed ? MOY_ENOMEM : moy_fs_publish(j->cur, b.p, b.n);
    moy_sb_free(&b);
    return rc;
}

// `_journal_rewrite`: the log as the kept entries, published whole.
static int rewrite(jr_t *j) {
    moy_sb_t b = moy_sb_grown(&STORE_MEM);
    moy_sb_put(&b, "", 0);
    for (size_t i = 0; i < j->n; i++) {
        const jent_t *e = &j->e[i];
        if (e->line == NULL) {
            continue;
        }
        if (e->moved) {                 // its step joined to the next (thin)
            char num[24];
            const char *v = i64(e->step, num);
            size_t k = moy_json_canon_set(e->line, e->line_e, "step", v, NULL, 0);
            char *t = k == MOY_JSON_DEEP ? NULL : moy_store_alloc(k + 1u);
            if (t == NULL) {
                b.failed = 1;
                break;
            }
            moy_json_canon_set(e->line, e->line_e, "step", v, t, k);
            moy_sb_put(&b, t, k);
            moy_store_free(t, k + 1u);
        } else {
            sb_canon(&b, e->line, e->line_e);
        }
        moy_sb_str(&b, "\n");
    }
    int rc = b.failed ? MOY_ENOMEM : moy_fs_publish(j->log, b.p, b.n);
    moy_sb_free(&b);
    j->torn = rc == 0 ? 0 : j->torn;
    if (rc == 0 && j->hold) {           // the lines held back are in it
        moy_sb_free(&j->tail);
        j->tail = moy_sb_grown(&STORE_MEM);
    }
    return rc;
}

static void drop_dead_cursors(jr_t *j) {
    size_t k = 0;
    for (size_t i = 0; i < j->nc; i++) {
        int live = 0;
        for (size_t e = 0; e < j->n && !live; e++) {
            live = same_name(j->e[e].file, j->e[e].file_n, j->c[i].file, j->c[i].file_n);
        }
        if (live) {
            j->c[k++] = j->c[i];
        }
    }
    j->nc = k;
}

static void remove_snap(jr_t *j, const jent_t *e) {
    char *p = e->snap != NULL ? moy_arena_join(&j->a, j->jdir, e->snap) : NULL;
    if (p != NULL) {
        moy_fs_remove(p);
    }
}

// `_journal_read_snap`: the snapshot, checked against its recorded length (and
// its stamp when it is a claimed backup), or MOY_FS_NONE.
static int read_snap(jr_t *j, const jent_t *e, moy_buf_t *out) {
    char *p = moy_arena_join(&j->a, j->jdir, e->snap);
    if (p == NULL) {
        return MOY_ENOMEM;
    }
    int rc = e->stamped ? moy_fs_read_stamped(p, out)
                        : moy_fs_read_file(p, (size_t)-1, out);
    if (rc != 0) {
        return MOY_FS_NONE;
    }
    uint32_t chars, crc;
    moy_fs_stamp(out->p, out->n, &chars, &crc);
    if ((e->has_len && (int64_t)chars != e->len) || (!e->has_len && !e->stamped && out->n == 0)) {
        moy_buf_free(out);
        return MOY_FS_NONE;
    }
    return 0;
}

int moy_journal_graduate(const char *cart, int value) {
    moy_arena_t a;
    memset(&a, 0, sizeof a);
    char *p = moy_arena_join(&a, cart, "manifest.json");
    moy_buf_t b;
    int done = 0;
    if (p != NULL && moy_fs_read(p, NULL, &b) == 0) {
        const char *s = moy_json_ws(b.p, b.p + b.n);
        const char *e = moy_json_value(s, b.p + b.n, 1u);
        if (e != NULL && moy_json_ws(e, b.p + b.n) == b.p + b.n && *s == '{') {
            // The flag is Moybyte's own field: manifest["moybyte"]["graduated"].
            static const char empty[] = "{}";
            const char *v, *ve, *g, *ge;
            if (!moy_json_get(s, e, "moybyte", &v, &ve) || *v != '{') {
                v = empty;
                ve = empty + 2;
            }
            int now = moy_json_get(v, ve, "graduated", &g, &ge) && moy_json_truthy(g, ge);
            if (now != (value != 0)) {
                const char *val = value ? "true" : NULL;
                size_t vn = moy_json_canon_set(v, ve, "graduated", val, NULL, 0);
                char *vt = vn == MOY_JSON_DEEP ? NULL : moy_arena_alloc(&a, vn + 1u);
                if (vt != NULL) {
                    moy_json_canon_set(v, ve, "graduated", val, vt, vn);
                    vt[vn] = 0;
                    size_t n = moy_json_canon_set(s, e, "moybyte", vt, NULL, 0);
                    char *t = n == MOY_JSON_DEEP ? NULL : moy_arena_alloc(&a, n + 1u);
                    if (t != NULL) {
                        moy_json_canon_set(s, e, "moybyte", vt, t, n);
                        done = moy_fs_publish(p, t, n) == 0;
                    }
                }
            }
        }
        moy_buf_free(&b);
    }
    moy_arena_free(&a);
    return done;
}

// The flag as the manifest holds it, or -1 where main.py is no block program's.
static int graduated(jr_t *j) {
    char *b = moy_arena_join(&j->a, j->cart, BLOCKS);
    const char *s, *e, *v, *ve, *g, *ge;
    if (b == NULL || !moy_fs_exists(b) || read_manifest(j, &s, &e) != 0) {
        return -1;
    }
    return moy_json_get(s, e, "moybyte", &v, &ve) && *v == '{'
           && moy_json_get(v, ve, "graduated", &g, &ge) && moy_json_truthy(g, ge);
}

static void apply_grad(jr_t *j, const jent_t *e) {
    if (e->has_grad) {
        moy_journal_graduate(j->cart, e->grad != 0);
    }
}

// -- what the manifest says (K_INFO) -------------------------------------------------

// Entry or manifest object `s`..`e`'s title and author, as json.dumps writes
// them, or `s`..`e` itself where it is a list; in the arena.
static char *info_of(jr_t *j, const char *s, const char *e) {
    moy_sb_t b = moy_sb_grown(&STORE_MEM);
    if (*s == '[') {
        sb_canon(&b, s, e);
    } else {
        moy_sb_str(&b, "{");
        for (size_t i = 0; i < 2u; i++) {
            const char *v, *ve;
            if (moy_json_get(s, e, INFO_KEYS[i], &v, &ve)) {
                moy_sb_str(&b, b.n > 1u ? ", \"" : "\"");
                moy_sb_str(&b, INFO_KEYS[i]);
                moy_sb_str(&b, "\": ");
                sb_canon(&b, v, ve);
            }
        }
        moy_sb_str(&b, "}");
    }
    char *t = b.failed ? NULL : moy_arena_dup(&j->a, b.p, b.n);
    moy_sb_free(&b);
    return t;
}

// The manifest's text in the arena, its object in `*s`..`*e`: 0 or an errno value.
static int read_manifest(jr_t *j, const char **s, const char **e) {
    char *p = moy_arena_join(&j->a, j->cart, INFO);
    moy_buf_t b;
    int rc = p == NULL ? MOY_ENOMEM : moy_fs_read(p, NULL, &b);
    if (rc != 0) {
        return rc;
    }
    char *t = moy_arena_dup(&j->a, b.p, b.n);
    if (t != NULL) {
        *s = moy_json_ws(t, t + b.n);
        *e = moy_json_value(*s, t + b.n, 1u);
    }
    moy_buf_free(&b);
    return t == NULL ? MOY_ENOMEM : *e == NULL || **s != '{' ? MOY_EINVAL : 0;
}

// Object `s`..`e` with the value at `keys` (`n` deep) set to `val`, NULL to
// drop it; in the arena, or NULL.
static char *with_key(jr_t *j, const char *s, const char *e, const char *const *keys,
                      size_t n, const char *val) {
    if (n > 1u) {
        static const char empty[] = "{}";
        const char *v, *ve;
        if (!moy_json_get(s, e, keys[0], &v, &ve) || *v != '{') {
            v = empty;
            ve = empty + 2;
        }
        val = with_key(j, v, ve, keys + 1, n - 1u, val);
        if (val == NULL) {
            return NULL;
        }
    }
    size_t k = moy_json_canon_set(s, e, keys[0], val, NULL, 0);
    char *t = k == MOY_JSON_DEEP ? NULL : moy_arena_alloc(&j->a, k + 1u);
    if (t != NULL) {
        moy_json_canon_set(s, e, keys[0], val, t, k);
        t[k] = 0;
    }
    return t;
}

// The manifest given what entry value `info` holds: 0, or an errno value.
static int put_info(jr_t *j, const char *info, const char *info_e) {
    const char *s, *e;
    int rc = read_manifest(j, &s, &e), list = *info == '[';
    char *t = NULL;
    for (size_t i = 0; rc == 0 && i < (list ? 1u : 2u); i++) {
        const char *v = info, *ve = info_e;
        char *vt = NULL;
        if ((list || moy_json_get(info, info_e, INFO_KEYS[i], &v, &ve))
            && (vt = moy_arena_dup(&j->a, v, (size_t)(ve - v))) == NULL) {
            return MOY_ENOMEM;
        }
        t = with_key(j, s, e, list ? LIST_KEYS : INFO_KEYS + i, list ? 3u : 1u, vt);
        if (t == NULL) {
            return MOY_ENOMEM;
        }
        s = t;
        e = t + strlen(t);
    }
    char *p = moy_arena_join(&j->a, j->cart, INFO);
    return rc != 0 ? rc : p == NULL ? MOY_ENOMEM : moy_fs_publish(p, s, (size_t)(e - s));
}

// -- the positions --------------------------------------------------------------------

static int of_file(const jent_t *e, const char *f, size_t fn) {
    return e->line != NULL && same_name(e->file, e->file_n, f, fn);
}

// The entry `c`'s file stands at, and the ones beside it (NULL for none).
static const jent_t *at_cursor(const jr_t *j, const cur_t *c, const jent_t **prev,
                               const jent_t **next) {
    const jent_t *now = NULL;
    *prev = *next = NULL;
    for (size_t k = 0; k < j->n; k++) {
        const jent_t *e = &j->e[k];
        if (!of_file(e, c->file, c->file_n)) {
            continue;
        }
        if (e->seq <= c->seq) {
            *prev = now;
            now = e;
        } else {
            *next = e;
            break;
        }
    }
    return now;
}

// Entry `e`'s neighbour in its file's history outside its step: where a walk
// of that step lands (redo: the step's last entry of the file).
static const jent_t *past_step(const jr_t *j, const jent_t *e, int redo) {
    const jent_t *to = redo ? e : NULL;
    for (size_t k = 0; k < j->n; k++) {
        const jent_t *x = &j->e[k];
        if (!of_file(x, e->file, e->file_n)) {
            continue;
        }
        if (redo ? x->seq > e->seq && x->step == e->step : x->seq < e->seq && x->step != e->step) {
            to = x;
        }
    }
    return to;
}

// `file`'s position put where step `at` left it. Whether it moved.
static int stand_at(jr_t *j, cur_t *c, int64_t at) {
    const jent_t *to = NULL;
    for (size_t k = 0; k < j->n; k++) {
        if (of_file(&j->e[k], c->file, c->file_n) && (to == NULL || j->e[k].step <= at)) {
            to = &j->e[k];
        }
    }
    int moved = to != NULL && to->seq != c->seq;
    if (moved) {
        c->seq = to->seq;
    }
    return moved;
}

// Whether the log still has step `at`: thinning may have joined it to another.
static int has_step(const jr_t *j, int64_t at) {
    int has = 0;
    for (size_t k = 0; k < j->n && !has; k++) {
        has = j->e[k].line != NULL && j->e[k].step == at;
    }
    return has;
}

// Where cursor `c` goes when step `step` is taken: NULL when it stays.
static const jent_t *step_target(const jr_t *j, const cur_t *c, int redo, int64_t step) {
    const jent_t *prev, *next;
    const jent_t *now = at_cursor(j, c, &prev, &next);
    const jent_t *e = redo ? next : now;
    return e != NULL && e->step == step ? past_step(j, e, redo) : NULL;
}

// The step a walk over `files` takes: the newest one behind, or the nearest
// one ahead; 0 for none.
static int64_t walk_step(const jr_t *j, int redo, const char *const *files, size_t nfiles) {
    int64_t best = 0;
    for (size_t i = 0; i < j->nc; i++) {
        const cur_t *c = &j->c[i];
        const jent_t *prev, *next;
        if (!in_files(c->file, c->file_n, files, nfiles)) {
            continue;
        }
        const jent_t *now = at_cursor(j, c, &prev, &next);
        const jent_t *e = redo ? next : now;
        if (e == NULL || past_step(j, e, redo) == NULL) {
            continue;
        }
        if (best == 0 || (redo ? e->step < best : e->step > best)) {
            best = e->step;
        }
    }
    return best;
}

// The log as the entries kept, then the dropped ones' snapshots removed and
// the map put down: a cut in it leaves files no line names, never a line
// whose snapshot is gone.
static int settle(jr_t *j) {
    int rc = rewrite(j);
    size_t keep = 0;
    for (size_t k = 0; rc == 0 && k < j->n; k++) {
        if (j->e[k].line == NULL) {
            remove_snap(j, &j->e[k]);
        } else {
            j->e[keep++] = j->e[k];
        }
    }
    if (rc == 0) {
        j->n = keep;
        drop_dead_cursors(j);
        rc = write_cursors(j);
    }
    return rc;
}

// -- the recordings (K_HELD) ------------------------------------------------------------

// A recording's bytes are in one place: the cart's file while its entry is
// the one the file stands at, else the entry's own file in the journal.
// `leave` moves the cart's file to the entry whose bytes it holds (`e`, where
// it is that one's), and `enter` moves an entry's back, each a rename, so
// whatever a cut left of an earlier move is put right on the way.
//
// A cut inside a rename leaves on FAT two names of the same clusters, where
// removing one frees the other's: the bytes are read, both names go, and the
// entry's file is written again.
//
// MOY_FS_NONE where the cart's file is no entry's: not ours to move.
static int leave(jr_t *j, const jent_t *e, const char *file, size_t fn, const char *live) {
    uint32_t crc = 0, n = 0;
    const jent_t *own = NULL, *twin = NULL;
    if (moy_fs_crc32_file(live, &crc, &n) != 0) {
        return 0;
    }
    for (size_t k = 0; k < j->n; k++) {
        const jent_t *x = &j->e[k];
        if (x->line == NULL || !of_file(x, file, fn) || x->kind != K_HELD || x->crc != (int64_t)crc
            || x->len != (int64_t)n) {
            continue;
        }
        const char *p = moy_arena_join(&j->a, j->jdir, x->snap);
        if (p == NULL) {
            return MOY_ENOMEM;
        }
        if (moy_fs_exists(p)) {
            twin = x;
        } else if (own == NULL || x == e) {
            own = x;
        }
    }
    const char *to = own != NULL ? moy_arena_join(&j->a, j->jdir, own->snap) : NULL;
    if (twin != NULL) {
        const char *p = moy_arena_join(&j->a, j->jdir, twin->snap);
        moy_buf_t b;
        int rc = moy_fs_read_file(p, (size_t)-1, &b);
        if (rc == 0) {
            moy_fs_remove(live);
            moy_fs_remove(p);
            rc = moy_fs_write_bytes(p, b.p, b.n);
            if (rc == 0 && to != NULL) {
                rc = moy_fs_write_bytes(to, b.p, b.n);
            }
            moy_buf_free(&b);
        }
        return rc;
    }
    if (to == NULL) {
        return MOY_FS_NONE;
    }
    int rc = moy_fs_rename(live, to);
    if (rc != 0) {
        moy_fs_mkdir(j->jdir);
        moy_fs_mkdir(j->sdir);
        rc = moy_fs_rename(live, to);
    }
    return rc;
}

// `*gone` where the bytes were given up (share) or lost.
static int enter(jr_t *j, const jent_t *e, const char *live, int *gone) {
    const char *p = moy_arena_join(&j->a, j->jdir, e->snap);
    if (p == NULL) {
        return MOY_ENOMEM;
    }
    *gone = !moy_fs_exists(p);
    return *gone ? 0 : moy_fs_rename(p, live);
}

// The recordings the journal holds brought within their share: the oldest's
// bytes go first, its entry stays.
static void share(jr_t *j) {
    int64_t total = 0;
    for (size_t k = j->n; k-- > 0;) {
        const jent_t *e = &j->e[k];
        if (e->line == NULL || e->kind != K_HELD) {
            continue;
        }
        char *p = moy_arena_join(&j->a, j->jdir, e->snap);
        if (p == NULL || !moy_fs_exists(p)) {
            continue;
        }
        total += e->len;
        if (total > (int64_t)MOY_JOURNAL_MAX_HELD) {
            moy_fs_remove(p);
        }
    }
}

// -- the walks ---------------------------------------------------------------------

typedef struct {
    cur_t *c;
    const jent_t *from, *to;
    char *live;
    moy_buf_t b;
    int gone, still, cut;       // cut: a recovery, which owns what lies there
    int64_t back;               // ...and the mark's `to`
} move_t;

// A program brought back: main.py is made of it again ("owed").
static int put_blocks(jr_t *j, const move_t *m) {
    const char *s = moy_json_ws(m->b.p, m->b.p + m->b.n);
    const char *e = moy_json_value(s, m->b.p + m->b.n, 1u);
    size_t k = e != NULL && *s == '{' ? moy_json_canon_set(s, e, "owed", "1", NULL, 0)
               : MOY_JSON_DEEP;
    char *t = k == MOY_JSON_DEEP ? NULL : moy_arena_alloc(&j->a, k + 1u);
    if (t == NULL) {
        return moy_fs_publish(m->live, m->b.p, m->b.n);
    }
    moy_json_canon_set(s, e, "owed", "1", t, k);
    return moy_fs_publish(m->live, t, k);
}

static int put_move(jr_t *j, move_t *m) {
    if (m->to->kind == K_HELD || (m->from != NULL && m->from->kind == K_HELD)) {
        int rc = leave(j, m->from, m->to->file, m->to->file_n, m->live);
        if (rc == MOY_FS_NONE && !m->cut) {
            m->still = 1;
            return 0;
        }
        if (rc == MOY_FS_NONE) {
            rc = moy_fs_remove(m->live);
        }
        if (rc != 0) {
            return rc;
        }
    }
    switch (m->to->kind) {
        case K_HELD:
            return enter(j, m->to, m->live, &m->gone);
        case K_INFO:
            return put_info(j, m->to->info, m->to->info_e);
        case K_ABSENT:
            moy_fs_forget_bak(m->live);
            if (moy_fs_exists(m->live)) {
                return moy_fs_remove(m->live);
            }
            return 0;
        default:
            if (same_name(m->to->file, m->to->file_n, BLOCKS, sizeof BLOCKS - 1u)) {
                return put_blocks(j, m);
            }
            return moy_fs_publish(m->live, m->b.p, m->b.n);
    }
}

// {"files": [...], "gone": [...], "note": ..., "marked": ...}: what a step moved;
// "at" too where only looked at (0 or more).
static int say_moves(const move_t *m, size_t n, const jent_t *note, int mark, int64_t at,
                     moy_buf_t *out) {
    moy_sb_t b = moy_sb_grown(&STORE_MEM);
    for (int gone = 0; gone < 2; gone++) {
        const char *sep = gone ? "], \"gone\": [" : "{\"files\": [";
        for (size_t i = 0; i < n; i++) {
            if (m[i].still || (gone && !m[i].gone)) {
                continue;
            }
            moy_sb_str(&b, sep);
            sb_quote(&b, m[i].to->file, m[i].to->file_n);
            sep = ", ";
        }
        if (*sep != ',') {
            moy_sb_str(&b, sep);
        }
    }
    moy_sb_str(&b, "], \"note\": ");
    if (note != NULL) {
        sb_canon(&b, note->note, note->note_e);
    } else {
        moy_sb_str(&b, "null");
    }
    if (at >= 0) {
        char num[24];
        moy_sb_str(&b, ", \"at\": ");
        moy_sb_str(&b, i64(at, num));
    }
    moy_sb_str(&b, mark ? ", \"marked\": true}" : ", \"marked\": false}");
    int rc = b.failed ? MOY_ENOMEM : 0;
    out->p = NULL;
    out->n = 0;
    if (rc == 0 && (out->p = moy_store_alloc(b.n + 1u)) == NULL) {
        rc = MOY_ENOMEM;
    }
    if (rc == 0) {
        memcpy(out->p, b.p, b.n);
        out->p[b.n] = 0;
        out->n = b.n;
    }
    moy_sb_free(&b);
    return rc;
}

static int append_to(const char *path, const char *t, size_t n);

#define UNTOLD INT64_MIN            // what a file is to hold, where nobody said

// THE MARK (moy_journal.h): the files a save or a walk is moving, the entry
// they go back to past (`to`; -1: where they stand), and with `begun` what the
// save makes of each (state_crc).
static int put_mark(jr_t *j, const char *const *files, size_t n, const move_t *m, int64_t to,
                    const int64_t *begun, int more) {
    char *p = moy_arena_join(&j->a, j->jdir, MARK), num[24];
    if (p == NULL) {
        return MOY_ENOMEM;
    }
    moy_sb_t b = moy_sb_grown(&STORE_MEM);
    moy_sb_str(&b, "{\"to\": ");
    moy_sb_str(&b, i64(to, num));
    moy_sb_str(&b, ", \"files\": [");
    for (size_t i = 0; i < n; i++) {
        const char *f = files != NULL ? files[i] : m[i].to->file;
        moy_sb_str(&b, i ? ", " : "");
        sb_quote(&b, f, strlen(f));
    }
    for (size_t i = 0; begun != NULL && i < n; i++) {
        moy_sb_str(&b, i ? ", " : "], \"crc\": [");
        moy_sb_str(&b, begun[i] == UNTOLD ? "null" : i64(begun[i], num));
    }
    moy_sb_str(&b, "]}\n");
    int rc = b.failed ? MOY_ENOMEM : more ? append_to(p, b.p, b.n) : moy_fs_write(p, b.p, b.n);
    moy_sb_free(&b);
    return rc;
}

// The first line of mark `t`..`te` that names the file, its end, or NULL: the
// entry it says (`to`) and what the save was to make of it (`crc`, UNTOLD). A
// line the power cut names no file that had moved yet.
static const char *in_mark(const char *t, const char *te, const char *f, size_t fn, int64_t *to,
                           int64_t *crc) {
    while (t < te) {
        const char *nl = memchr(t, '\n', (size_t)(te - t)), *le = nl != NULL ? nl : te;
        const char *s = moy_json_ws(t, le), *e = moy_json_value(s, le, 1u);
        const char *v, *ve, *fs, *fe, *k, *ke;
        moy_json_iter_t it;
        if (e != NULL && *s == '{' && moy_json_get(s, e, "to", &v, &ve)
            && moy_json_int(v, ve, to) == 1 && moy_json_get(s, e, "files", &fs, &fe)
            && *fs == '[') {
            size_t i = 0;
            int hit = 0;
            moy_json_iter(&it, fs, fe);
            while (!hit && moy_json_next(&it, &k, &ke, &v, &ve)) {
                hit = moy_json_str_is(v, ve, f, fn);
                i += !hit;
            }
            *crc = UNTOLD;
            if (hit && moy_json_get(s, e, "crc", &fs, &fe) && *fs == '[') {
                moy_json_iter(&it, fs, fe);
                while (moy_json_next(&it, &k, &ke, &v, &ve)) {
                    if (i-- == 0) {
                        *crc = moy_json_int(v, ve, crc) == 1 ? *crc : UNTOLD;
                        break;
                    }
                }
            }
            if (hit) {
                return le;
            }
        }
        t = le + 1;
    }
    return NULL;
}

static int unmark(jr_t *j) {
    char *p = moy_arena_join(&j->a, j->jdir, MARK);
    int rc = p == NULL ? MOY_ENOMEM : moy_fs_remove(p);
    return rc == MOY_ENOENT ? 0 : rc;
}

// A save of `files` by itself begins: what an earlier one the store refused
// was to make of any of them is no more, and its lines go.
static int supersede(jr_t *j, const char *const *files, size_t n) {
    char *p = moy_arena_join(&j->a, j->jdir, MARK);
    moy_buf_t b;
    if (p == NULL) {
        return MOY_ENOMEM;
    }
    if (!moy_fs_exists(p) || moy_fs_read_file(p, (size_t)-1, &b) != 0) {
        return 0;
    }
    size_t kept = 0;
    for (size_t at = 0, end; at < b.n; at = end) {
        const char *nl = memchr(b.p + at, '\n', b.n - at);
        int64_t to, crc;
        int hit = 0;
        end = nl != NULL ? (size_t)(nl - b.p) + 1u : b.n;
        for (size_t i = 0; i < n && !hit; i++) {
            hit = in_mark(b.p + at, b.p + end, files[i], strlen(files[i]), &to, &crc) != NULL;
        }
        if (!hit) {
            memmove(b.p + kept, b.p + at, end - at);
            kept += end - at;
        }
    }
    int rc = kept == b.n ? 0 : kept != 0 ? moy_fs_write(p, b.p, kept) : MOY_FS_NONE;
    moy_buf_free(&b);
    return rc != 0 ? unmark(j) : 0;
}

// `files` standing at step `at` (-1: where they stand), the entry each cursor
// stood at before in `was`.
static void stand_all(jr_t *j, const char *const *files, size_t nfiles, int64_t at,
                      move_t *was) {
    const jent_t *prev, *next;
    for (size_t i = 0; i < j->nc; i++) {
        if (was != NULL) {
            was[i].from = at_cursor(j, &j->c[i], &prev, &next);
        }
        if (at >= 0 && in_files(j->c[i].file, j->c[i].file_n, files, nfiles)) {
            stand_at(j, &j->c[i], at);
        }
    }
}

// Whether the step is told whole by its files' texts and the step `at` that
// leaves them so: no recording, no file but `files`, not the manifest's title and
// author, no graduation to put back.
static int plain(jr_t *j, const move_t *m, size_t n, const char *const *files,
                 size_t nfiles, int64_t at) {
    for (size_t i = 0; i < n; i++) {
        const jent_t *to = m[i].to;
        if (to->kind == K_HELD || of_manifest(to->file, to->file_n) == 1
            || (m[i].from != NULL && m[i].from->kind == K_HELD)
            || !in_files(to->file, to->file_n, files, nfiles)
            || (to->has_grad && (to->grad != 0) != graduated(j))) {
            return 0;
        }
    }
    const jent_t *prev, *next;
    for (size_t i = 0; i < j->nc; i++) {
        cur_t c = j->c[i];
        if (!in_files(c.file, c.file_n, files, nfiles)) {
            continue;
        }
        const jent_t *want = at_cursor(j, &c, &prev, &next);
        for (size_t k = 0; k < n; k++) {
            want = m[k].c == &j->c[i] ? m[k].to : want;
        }
        stand_at(j, &c, at);
        if (at_cursor(j, &c, &prev, &next) != want) {
            return 0;
        }
    }
    return 1;
}

static int go(const char *cart, int how, const char *const *files, size_t nfiles,
              int64_t at, moy_jtext_fn look, void *ctx, moy_buf_t *out) {
    jr_t j;
    int rc = jr_open(&j, cart);
    if (rc == 0) {
        rc = load_entries(&j);
    }
    if (rc == 0 && j.n) {
        rc = load_cursors(&j);
    }
    int redo = how == MOY_JOURNAL_REDO, put = how == MOY_JOURNAL_GO;
    move_t *m = rc == 0 && j.nc ? moy_arena_alloc(&j.a, j.nc * sizeof(move_t)) : NULL;
    if (m != NULL) {
        memset(m, 0, j.nc * sizeof(move_t));
        stand_all(&j, files, nfiles, at, m);
    }
    int64_t step = m != NULL && !put ? walk_step(&j, redo, files, nfiles) : 0;
    if (rc != 0 || j.nc == 0 || (m != NULL && step == 0 && !put)) {
        moy_arena_free(&j.a);
        return rc ? -rc : 0;
    }
    size_t n = 0;
    const jent_t *note = NULL;
    int ok = 1, held = 0;
    if (m == NULL) {
        moy_arena_free(&j.a);
        return -MOY_ENOMEM;
    }
    // every snapshot read before any file moves: a damaged one refuses the step
    for (size_t i = 0; i < j.nc && ok && rc == 0; i++) {
        const jent_t *prev, *next;
        const jent_t *was = m[i].from, *now = at_cursor(&j, &j.c[i], &prev, &next);
        const jent_t *to = step ? step_target(&j, &j.c[i], redo, step) : NULL;
        if (to == NULL) {
            if (now == NULL || (now == was && !(put && in_files(now->file, now->file_n,
                                                               files, nfiles)))) {
                continue;
            }
            to = now;
        }
        move_t *x = &m[n];
        x->c = &j.c[i];
        x->from = was;
        x->to = to;
        x->live = moy_arena_join(&j.a, cart, to->file);
        if (x->live == NULL) {
            rc = MOY_ENOMEM;
            break;
        }
        ok = to->kind != K_SNAP || read_snap(&j, to, &x->b) == 0;
        n += ok ? 1u : 0u;
    }
    for (size_t k = 0; k < j.n; k++) {
        if (j.e[k].step == step && j.e[k].note != NULL) {
            note = &j.e[k];
        }
    }
    if (look != NULL) {
        int64_t to = redo ? step : step - 1;
        ok = ok && rc == 0 && plain(&j, m, n, files, nfiles, to);
        for (size_t i = 0; i < n && ok; i++) {
            const jent_t *t = m[i].to;
            if (t->kind == K_INFO) {
                look(ctx, t->file, t->info, (size_t)(t->info_e - t->info));
            } else {
                look(ctx, t->file, t->kind == K_ABSENT ? NULL : m[i].b.p, m[i].b.n);
            }
        }
        rc = ok ? say_moves(m, n, note, 0, to, out) : rc;
        goto out;
    }
    int mark = n > 1u;
    if (mark && ok && rc == 0) {
        rc = put_mark(&j, NULL, n, m, -1, NULL, 0);
    }
    for (size_t i = 0; i < n && ok && rc == 0; i++) {
        rc = m[i].from == m[i].to ? 0 : put_move(&j, &m[i]);
        moy_store_yield();
        held |= m[i].from != NULL && m[i].from->kind == K_HELD;
    }
    if (ok && rc == 0) {
        for (size_t i = 0; i < n; i++) {
            m[i].c->seq = m[i].to->seq;
            apply_grad(&j, m[i].to);
        }
        rc = write_cursors(&j);         // the position last: a cut before it, and the
                                        // next press takes the same step whole
    }
    if (ok && rc == 0) {
        rc = say_moves(m, n, note, mark, -1, out);
    }
    if (held && rc == 0) {
        share(&j);
    }
out:
    for (size_t i = 0; i < n; i++) {
        moy_buf_free(&m[i].b);
    }
    moy_arena_free(&j.a);
    return rc ? -rc : ok;
}

int moy_journal_walk(const char *cart, int how, const char *const *files, size_t nfiles,
                     int64_t at, moy_buf_t *out) {
    return go(cart, how, files, nfiles, at, NULL, NULL, out);
}

int moy_journal_look(const char *cart, int redo, const char *const *files, size_t nfiles,
                     int64_t at, moy_jtext_fn fn, void *ctx, moy_buf_t *out) {
    return go(cart, redo ? MOY_JOURNAL_REDO : MOY_JOURNAL_UNDO, files, nfiles, at, fn, ctx,
              out);
}

int moy_journal_can(const char *cart, int redo, const char *const *files,
                    size_t nfiles, int64_t at) {
    jr_t j;
    int ok = 0;
    if (jr_open(&j, cart) == 0 && load_entries(&j) == 0 && j.n
        && load_cursors(&j) == 0) {
        stand_all(&j, files, nfiles, at, NULL);
        if (redo == 2) {
            ok = (walk_step(&j, 0, files, nfiles) ? 1 : 0)
                 | (walk_step(&j, 1, files, nfiles) ? 2 : 0);
        } else {
            ok = walk_step(&j, redo, files, nfiles) != 0;
        }
    }
    moy_arena_free(&j.a);
    return ok;
}

// -- thinning --------------------------------------------------------------------------

// Whether entry `k` is its file's first: what the file was before any step, which
// no walk passes.
static int is_first(const jr_t *j, size_t k) {
    for (size_t i = 0; i < k; i++) {
        if (of_file(&j->e[i], j->e[k].file, j->e[k].file_n)) {
            return 0;
        }
    }
    return 1;
}

// The steps a walk over every file takes, oldest first, in `s`: how many. In
// `*done` how many of them, from the oldest, no undo took back.
static size_t steps_of(jr_t *j, int64_t *s, size_t *done) {
    size_t n = 0;
    int64_t undone = 0;
    for (size_t k = 0; k < j->n; k++) {
        const jent_t *e = &j->e[k];
        if (e->line == NULL || is_first(j, k)) {
            continue;
        }
        const cur_t *c = cursor_of(j, e->file, e->file_n);
        if ((c == NULL || c->seq < e->seq) && (undone == 0 || e->step < undone)) {
            undone = e->step;
        }
        size_t i = n;
        while (i > 0 && s[i - 1u] > e->step) {
            i--;
        }
        if (i == 0 || s[i - 1u] != e->step) {
            memmove(&s[i + 1u], &s[i], (n - i) * sizeof *s);
            s[i] = e->step;
            n++;
        }
    }
    for (*done = 0; *done < n && (undone == 0 || s[*done] < undone);) {
        ++*done;
    }
    return n;
}

// Whether two entries of one file say the same, by the log alone.
static int same_entry(const jent_t *a, const jent_t *b) {
    if (a->kind != b->kind || a->has_grad != b->has_grad || (a->has_grad && a->grad != b->grad)) {
        return 0;
    }
    return a->kind == K_ABSENT
           || (a->kind == K_SNAP && a->has_len && b->has_len && a->has_crc && b->has_crc
               && a->len == b->len && a->crc == b->crc)
           || (a->kind == K_INFO
               && same_name(a->info, (size_t)(a->info_e - a->info),
                            b->info, (size_t)(b->info_e - b->info)));
}

// What step `n` left as it was goes from it: a step of nothing else is none, for
// an undo of it would change nothing.
static size_t drop_same(jr_t *j, int64_t n) {
    size_t gone = 0;
    for (size_t k = 0; k < j->n; k++) {
        jent_t *e = &j->e[k];
        const jent_t *was = NULL;
        for (size_t i = 0; e->line != NULL && e->step == n && i < k; i++) {
            was = of_file(&j->e[i], e->file, e->file_n) ? &j->e[i] : was;
        }
        if (was != NULL && same_entry(was, e)) {
            cur_t *c = cursor_of(j, e->file, e->file_n);
            if (c != NULL && c->seq == e->seq) {
                c->seq = was->seq;
            }
            e->line = NULL;
            gone++;
        }
    }
    return gone;
}

// Step `s` made part of `n`, the one right after it: the state between them goes,
// and every state left is one the cart was in. No entry says `s` any more, so a
// document that stood at it knows (has_step).
static size_t join(jr_t *j, int64_t s, int64_t n) {
    size_t gone = 0;
    for (size_t k = 0; k < j->n; k++) {
        jent_t *e = &j->e[k];
        if (e->line == NULL || e->step != s || is_first(j, k)) {
            continue;
        }
        int both = 0;
        for (size_t i = k + 1u; i < j->n && !both; i++) {
            both = j->e[i].step == n && of_file(&j->e[i], e->file, e->file_n);
        }
        if (both) {
            e->line = NULL;
            gone++;
        } else {
            e->step = n;
            e->moved = 1;
        }
    }
    return gone + drop_same(j, n);
}

static int wrote(const jr_t *j, int64_t s, const jent_t *e) {
    for (size_t k = 0; k < j->n; k++) {
        if (j->e[k].step == s && of_file(&j->e[k], e->file, e->file_n) && !is_first(j, k)) {
            return 1;
        }
    }
    return 0;
}

// Whether the steps `a` and `b` wrote the same files, no more and no fewer.
static int same_files(const jr_t *j, int64_t a, int64_t b) {
    for (size_t k = 0; k < j->n; k++) {
        const jent_t *e = &j->e[k];
        if (e->line != NULL && (e->step == a || e->step == b) && !is_first(j, k)
            && !wrote(j, e->step == a ? b : a, e)) {
            return 0;
        }
    }
    return 1;
}

// Step `s`, the oldest, off the history: what its files were before it goes,
// and what it made of them is the first state of each.
static size_t cut_oldest(jr_t *j, int64_t s) {
    size_t gone = 0;
    for (size_t k = 0; k < j->n; k++) {
        const jent_t *e = &j->e[k];
        if (e->line == NULL || e->step != s) {
            continue;
        }
        for (size_t i = 0; i < k; i++) {
            if (of_file(&j->e[i], e->file, e->file_n)) {
                j->e[i].line = NULL;
                gone++;
            }
        }
    }
    return gone;
}

static size_t live_entries(const jr_t *j) {
    size_t n = 0;
    for (size_t k = 0; k < j->n; k++) {
        n += j->e[k].line != NULL;
    }
    return n;
}

static int over(const jr_t *j) {
    return live_entries(j) > MOY_JOURNAL_MAX_ENTRIES
           || total_len(j) > (int64_t)MOY_JOURNAL_MAX_BYTES;
}

// THE BUDGET (moy_journal.h), a pass at a time until the journal is within it.
// A step joined to one of other files would take those along in an undo that
// asks for its own alone; one joined over the steps between would leave a state
// of files of different ages. Where no two neighbours wrote the same, only the
// oldest end can go without either. The state before the newest step stays, so
// an undo takes back the last save whatever a file weighs.
static int thin(jr_t *j) {
    int64_t *s = NULL;
    size_t dropped = 0, thinned = 0;
    while (over(j)) {
        size_t done = 0;
        if (s == NULL && (s = moy_arena_alloc(&j->a, (j->n + 1u) * sizeof *s)) == NULL) {
            return -MOY_ENOMEM;
        }
        steps_of(j, s, &done);
        if (done < 3u) {
            break;
        }
        size_t joined = 0;
        for (size_t i = 0; i < (done - 1u) / 2u; i++) {
            if (same_files(j, s[i], s[i + 1u])) {
                dropped += join(j, s[i], s[i + 1u]);
                joined++;
                i++;
            }
        }
        for (size_t i = 0; joined == 0 && i < (done + 3u) / 4u; i++) {
            dropped += cut_oldest(j, s[i]);
        }
        thinned = 1;
    }
    if (thinned == 0) {
        return 0;
    }
    int rc = settle(j);
    return rc ? -rc : (int)dropped;
}

int moy_journal_compact(const char *cart) {
    jr_t j;
    int rc = jr_open(&j, cart);
    if (rc == 0) {
        rc = load_entries(&j);
    }
    if (rc == 0 && j.n) {
        rc = load_cursors(&j);
        rc = rc == 0 ? thin(&j) : -rc;
    } else {
        rc = rc ? -rc : 0;
    }
    moy_arena_free(&j.a);
    return rc;
}

// -- the commit ----------------------------------------------------------------------

// The live file's spent publish backup claimed when its stamp is these
// bytes', else the bytes written.
static int put_snap(const char *live, const char *dest, const char *data,
                    size_t n, uint32_t chars, uint32_t crc, int *stamped) {
    *stamped = 0;
    if (moy_fs_claim(live, dest, chars, crc)) {
        *stamped = 1;
        return 0;
    }
    return moy_fs_write(dest, data, n);
}

// `s/NNNN-<file>`, in the arena.
static char *snap_name(jr_t *j, int64_t seq, const char *file) {
    size_t fn = strlen(file), k = 2;
    char num[24], *snap = moy_arena_alloc(&j->a, fn + 32u);
    const char *digits = i64(seq, num);
    size_t dn = strlen(digits);
    if (snap == NULL) {
        return NULL;
    }
    memcpy(snap, SNAPS "/", 2);
    for (size_t pad = dn; pad < 4; pad++) {
        snap[k++] = '0';
    }
    memcpy(snap + k, digits, dn);
    k += dn;
    snap[k++] = '-';
    for (size_t i = 0; i < fn; i++) {
        snap[k++] = file[i] == '/' ? '_' : file[i];
    }
    snap[k] = 0;
    return snap;
}

// What an entry says its file became.
typedef struct {
    int kind;
    const char *data;           // K_SNAP: the bytes; K_INFO: the object's text
    size_t n;
    uint32_t len, crc;
    int grad;
    int base;                   // found in the cart, not saved by the Editor
} state_t;

static uint64_t mix(uint64_t h, const char *s, const char *e) {
    for (; s < e; s++) {
        h = (h ^ (uint8_t)*s) * 0x100000001b3ull;
    }
    h ^= h >> 32;
    return h * 0x9e3779b97f4a7c15ull;
}

// What blocks.json says of main.py and nothing of the program
// (runtime/carts/moy_carts.py, "THE CODE FOLLOWS").
static int of_code(const char *k, const char *ke) {
    static const char *const keys[] = { "made", "owed" };
    for (size_t i = 0; i < 2u; i++) {
        if (moy_json_str_is(k, ke, keys[i], strlen(keys[i]))) {
            return 1;
        }
    }
    return 0;
}

// The program blocks.json's text `t` holds as a number that does not depend on
// the order of its objects' members: a board's dict keeps none. 0: no program,
// or one nested too deep.
static uint64_t digest(const char *t, size_t n) {
    struct {
        moy_json_iter_t it;
        uint64_t sum, key;
    } st[MOY_JSON_DEPTH];
    uint32_t d = 0;
    const char *v = moy_json_ws(t, t + n), *e = moy_json_value(v, t + n, 1u), *k, *ke;
    if (e == NULL || *v != '{') {
        return 0;
    }
    for (;;) {
        uint64_t h;
        if (*v == '{' || *v == '[') {
            if (d == MOY_JSON_DEPTH) {
                return 0;
            }
            moy_json_iter(&st[d].it, v, e);
            st[d].sum = (uint8_t)*v;
            d++;
            h = 0;
        } else {
            h = mix(0xcbf29ce484222325ull, v, e);
        }
        for (;;) {
            if (d == 0) {
                return h | 1u;
            }
            if (h != 0) {               // a member of the open one is done
                uint64_t *sum = &st[d - 1u].sum;
                *sum = st[d - 1u].it.obj ? *sum + h * (st[d - 1u].key | 1u)
                       : (*sum ^ h) * 0x9e3779b97f4a7c15ull + 1u;
            }
            int more;
            do {
                more = moy_json_next(&st[d - 1u].it, &k, &ke, &v, &e);
            } while (more && d == 1u && of_code(k, ke));
            if (more) {
                st[d - 1u].key = st[d - 1u].it.obj ? mix(0x84222325cbf29ce4ull, k, ke) : 0;
                break;
            }
            h = st[--d].sum;
            h = mix(0xcbf29ce484222325ull, (const char *)&h, (const char *)(&h + 1)) | 1u;
        }
    }
}

static int same_state(jr_t *j, const jent_t *e, const state_t *s) {
    if (e->kind != s->kind) {
        return 0;
    }
    if (e->kind == K_ABSENT) {
        return 1;
    }
    if (e->kind == K_INFO) {
        const char *t = info_of(j, e->info, e->info_e);
        return t != NULL && strcmp(t, s->data) == 0;
    }
    int blocks = e->kind == K_SNAP && same_name(e->file, e->file_n, BLOCKS, sizeof BLOCKS - 1u);
    if (e->has_crc) {
        if (e->has_len && e->len == (int64_t)s->len && e->crc == (int64_t)s->crc) {
            return 1;
        }
        if (!blocks) {
            return 0;
        }
    }
    moy_buf_t b;
    int same = 0;
    if (read_snap(j, e, &b) == 0) {
        same = b.n == s->n && memcmp(b.p, s->data, s->n) == 0;
        if (!same && blocks) {
            uint64_t h = digest(b.p, b.n);
            same = h != 0 && h == digest(s->data, s->n);
        }
        moy_buf_free(&b);
    }
    return same;
}

// The entry of `file`'s state `s` put down: the snapshot, the line, the
// position, in that order. `step` 0 opens a step.
static int append_to(const char *path, const char *t, size_t n) {
    s_gen++;
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f;
    int rc = moy_vol_at(path, &v, &rest);
    if (rc == 0) {
        rc = moy_vol_open(&v, rest, MOY_VOL_APPEND, &f);
    }
    if (rc == 0) {
        rc = moy_vol_write(f, t, n);
        int rc2 = moy_vol_close(f);
        rc = rc != 0 ? rc : rc2;
    }
    return rc;
}

// Lines onto the log, never onto one the power cut.
static int put_lines(jr_t *j, const char *t, size_t n) {
    int rc = j->torn ? append_to(j->log, "\n", 1) : 0;
    j->torn = rc != 0;
    return rc == 0 ? append_to(j->log, t, n) : rc;
}

static int put_entry(jr_t *j, const char *file, const state_t *s, moy_jstep_t *st) {
    int grad = s->base && strcmp(file, "main.py") == 0 ? graduated(j) : s->grad;
    size_t fn = strlen(file);
    int64_t seq = j->top + 1;           // past the ones just cut: the mark's `to` may name one
    char num[24], *snap = NULL;
    int stamped = 0, rc = 0;
    if (s->kind == K_SNAP || s->kind == K_HELD) {
        snap = snap_name(j, seq, file);
        if (snap == NULL) {
            return MOY_ENOMEM;
        }
    }
    if (s->kind != K_SNAP && !moy_fs_exists(j->jdir)) {
        moy_fs_mkdir(j->jdir);
    }
    if (s->kind == K_SNAP) {
        char *dest = moy_arena_join(&j->a, j->jdir, snap);
        char *live = moy_arena_join(&j->a, j->cart, file);
        if (dest == NULL || live == NULL) {
            return MOY_ENOMEM;
        }
        rc = put_snap(live, dest, s->data, s->n, s->len, s->crc, &stamped);
        if (rc != 0) {                  // the folders are made by failing to write in them
            moy_fs_mkdir(j->jdir);
            moy_fs_mkdir(j->sdir);
            rc = put_snap(live, dest, s->data, s->n, s->len, s->crc, &stamped);
        }
        if (rc != 0) {
            return rc;
        }
    }
    moy_sb_t b = moy_sb_grown(&STORE_MEM);
    moy_sb_str(&b, "{\"seq\": ");
    moy_sb_str(&b, i64(seq, num));
    moy_sb_str(&b, ", \"ts\": ");
    moy_sb_str(&b, i64(st->ts, num));
    moy_sb_str(&b, ", \"file\": ");
    sb_quote(&b, file, fn);
    if (snap != NULL) {
        moy_sb_str(&b, s->kind == K_HELD ? ", \"held\": " : ", \"snap\": ");
        sb_quote(&b, snap, strlen(snap));
        moy_sb_str(&b, ", \"len\": ");
        moy_sb_str(&b, i64(s->len, num));
        moy_sb_str(&b, ", \"crc\": ");
        moy_sb_str(&b, i64(s->crc, num));
    } else if (s->kind == K_ABSENT) {
        moy_sb_str(&b, ", \"absent\": 1");
    } else {
        moy_sb_str(&b, ", \"info\": ");
        moy_sb_put(&b, s->data, s->n);
    }
    if (stamped) {
        moy_sb_str(&b, ", \"stamped\": 1");
    }
    if (grad >= 0) {
        moy_sb_str(&b, ", \"grad\": ");
        moy_sb_str(&b, i64(grad, num));
    }
    if (st->step != 0) {
        moy_sb_str(&b, ", \"step\": ");
        moy_sb_str(&b, i64(st->step, num));
    } else if (st->note != NULL && st->note_n) {
        const char *x = moy_json_ws(st->note, st->note + st->note_n);
        const char *xe = moy_json_value(x, st->note + st->note_n, 1u);
        if (xe != NULL) {
            moy_sb_str(&b, ", \"note\": ");
            sb_canon(&b, x, xe);
        }
    }
    moy_sb_str(&b, "}\n");
    if (b.failed) {
        moy_sb_free(&b);
        return MOY_ENOMEM;
    }
    rc = 0;
    if (!j->hold) {
        rc = put_lines(j, b.p, b.n);
    } else {
        moy_sb_put(&j->tail, b.p, b.n);
        rc = j->tail.failed ? MOY_ENOMEM : 0;
    }
    // the new entry, as the rest of the call reads it
    size_t line_n = b.n - 1u;
    char *line = rc == 0 ? moy_arena_dup(&j->a, b.p, line_n) : NULL;
    moy_sb_free(&b);
    if (rc != 0) {
        return rc;
    }
    if (line == NULL) {
        return MOY_ENOMEM;
    }
    jent_t ne;
    memset(&ne, 0, sizeof ne);
    ne.seq = seq;
    ne.step = st->step != 0 ? st->step : seq;
    ne.kind = s->kind;
    ne.file = moy_arena_dup(&j->a, file, fn);
    ne.file_n = fn;
    ne.snap = snap;
    if (s->kind == K_INFO && !moy_json_get(line, line + line_n, "info", &ne.info, &ne.info_e)) {
        return MOY_EINVAL;
    }
    ne.has_len = ne.has_crc = snap != NULL;
    ne.len = s->len;
    ne.crc = s->crc;
    ne.stamped = stamped;
    ne.has_grad = grad >= 0;
    ne.grad = grad;
    ne.line = line;
    ne.line_e = line + line_n;
    if (ne.file == NULL || add_entry(j, &ne) != 0) {
        return MOY_ENOMEM;
    }
    rc = cursor_put(j, ne.file, fn, seq);
    if (rc == 0) {
        rc = write_cursors(j);          // the position last
    }
    if (st->step == 0) {
        st->step = seq;
    }
    st->seq = (uint32_t)seq;
    return rc;
}

// What lies ahead of `file`, and of `set`, cut: how many entries.
static size_t cut_ahead(jr_t *j, const char *file, const char *const *set, size_t nset) {
    size_t cut = 0, fn = strlen(file);
    for (size_t k = 0; k < j->n; k++) {
        jent_t *e = &j->e[k];
        const cur_t *ec = cursor_of(j, e->file, e->file_n);
        if ((ec == NULL || e->seq > ec->seq)
            && (same_name(e->file, e->file_n, file, fn)
                || (set != NULL && in_files(e->file, e->file_n, set, nset)))) {
            e->line = NULL;
            cut++;
        }
    }
    return cut;
}

// `file`'s new state `s` recorded, unless it is the one it stands at.
static int commit(jr_t *j, const char *file, const state_t *s, moy_jstep_t *st) {
    size_t fn = strlen(file);
    const jent_t *prev, *next, *now = NULL;
    cur_t *c = cursor_of(j, file, fn);
    int moved = 0, rc = 0;
    st->seq = 0;
    if (c != NULL) {
        moved = st->at >= 0 && stand_at(j, c, st->at);
        now = at_cursor(j, c, &prev, &next);
    }
    int same = now != NULL && same_state(j, now, s);
    // the document is that step's, whatever its text says: the step's bytes go back
    if (now != NULL && !same && st->exact && has_step(j, st->at)) {
        move_t m = { .c = c, .to = now, .cut = 1,
                     .live = moy_arena_join(&j->a, j->cart, file) };
        rc = m.live == NULL ? MOY_ENOMEM : now->kind == K_SNAP ? read_snap(j, now, &m.b) : 0;
        if (rc == 0) {
            rc = put_move(j, &m);
        }
        moy_buf_free(&m.b);
        same = moved = rc == 0;
    }
    if (same) {
        if (moved) {
            apply_grad(j, now);
        }
        // gone back in a step that made a new state of another file: nothing is ahead of it
        if (moved && st->step != 0 && cut_ahead(j, file, NULL, 0) && (rc = settle(j)) != 0) {
            return rc;
        }
        return moved ? write_cursors(j) : 0;
    }
    // A new state cuts what lies ahead of its file and of the step's set.
    if (cut_ahead(j, file, st->set, st->nset) && (rc = settle(j)) != 0) {
        return rc;
    }
    rc = put_entry(j, file, s, st);
    if (rc == 0 && over(j)) {
        rc = thin(j);
        rc = rc < 0 ? -rc : 0;
    }
    return rc;
}

static int load(jr_t *j, const char *cart) {
    int rc = jr_open(j, cart);
    if (rc == 0) {
        rc = load_entries(j);
    }
    return rc == 0 ? load_cursors(j) : rc;
}

// What `hold` held back: the lines, then the positions.
static int flush(jr_t *j) {
    int rc = j->tail.n ? put_lines(j, j->tail.p, j->tail.n) : 0;
    moy_sb_free(&j->tail);
    j->hold = 0;
    return rc == 0 && j->cur_due ? write_cursors(j) : rc;
}

// What the manifest `m`..`e` says, its title and author or (`info` 2) its scenes.
static int info_state(jr_t *j, int info, const char *m, const char *e, state_t *s) {
    static const char none[] = "[]";
    memset(s, 0, sizeof *s);
    s->grad = -1;
    for (size_t i = 0; info == 2 && i < 3u; i++) {
        if (!moy_json_get(m, e, LIST_KEYS[i], &m, &e) || *m != (i < 2u ? '{' : '[')) {
            m = none;
            e = none + 2;
            break;
        }
    }
    s->kind = K_INFO;
    s->data = info_of(j, m, e);
    s->n = s->data != NULL ? strlen(s->data) : 0;
    return s->data == NULL ? MOY_ENOMEM : 0;
}

// The state `data` (NULL: no file) is, for `file`; what the manifest says is
// read from it.
static int state_of(jr_t *j, const char *file, const char *data, size_t n, state_t *s) {
    int info = of_manifest(file, strlen(file));
    if (info) {
        const char *m, *e;
        int rc = read_manifest(j, &m, &e);
        return rc != 0 ? rc : info_state(j, info, m, e, s);
    }
    memset(s, 0, sizeof *s);
    s->grad = -1;
    if (data == NULL) {
        s->kind = K_ABSENT;
        return 0;
    }
    s->data = data;
    s->n = n;
    moy_fs_stamp(data, n, &s->len, &s->crc);
    return 0;
}

int moy_journal_append(const char *cart, const char *file, const char *data,
                       size_t n, int grad, moy_jstep_t *st) {
    jr_t j;
    state_t s;
    st->seq = 0;
    int rc = load(&j, cart);
    if (rc == 0) {
        rc = state_of(&j, file, data, n, &s);
    }
    if (rc == 0) {
        s.grad = grad;
        rc = commit(&j, file, &s, st);
    }
    if (rc == 0 && st->seq != 0 && grad >= 0) {
        moy_journal_graduate(cart, grad != 0);
    }
    moy_arena_free(&j.a);
    return rc;
}

// The state of `file` in the cart now: 0, MOY_FS_NONE where it is there and
// not to be read, or an errno value. `b` holds its bytes.
static int state_now(jr_t *j, const char *file, int sound, moy_buf_t *b, state_t *s) {
    char *live = moy_arena_join(&j->a, j->cart, file);
    b->p = NULL;
    b->n = 0;
    if (live == NULL) {
        return MOY_ENOMEM;
    }
    if (sound) {
        memset(s, 0, sizeof *s);
        s->grad = -1;
        s->kind = moy_fs_crc32_file(live, &s->crc, &s->len) == 0 ? K_HELD : K_ABSENT;
        return 0;
    }
    if (of_manifest(file, strlen(file))) {
        int rc = state_of(j, file, NULL, 0, s);
        return rc == 0 || rc == MOY_ENOMEM ? rc : MOY_FS_NONE;
    }
    int got = moy_fs_read(live, NULL, b);
    if (got != 0 && moy_fs_exists(live)) {
        return MOY_FS_NONE;
    }
    return state_of(j, file, got == 0 ? (b->p != NULL ? b->p : "") : NULL, b->n, s);
}

// A state in one number, as THE MARK keeps it: -1 for no file.
static int64_t state_crc(const state_t *s) {
    return s->kind == K_ABSENT ? -1 : s->kind == K_INFO ? (int64_t)moy_fs_crc32(0, s->data, s->n)
           : (int64_t)s->crc;
}

// What `f` comes to hold; a recording where `sound`, and for what the manifest
// says its data is the manifest's.
static int64_t begun(jr_t *j, const moy_jfile_t *f, int sound) {
    int info = of_manifest(f->file, strlen(f->file));
    state_t s;
    if (sound) {
        return f->data == NULL ? -1 : (int64_t)moy_fs_crc32(0, f->data, f->n);
    }
    if (info && f->data != NULL) {
        const char *m = moy_json_ws(f->data, f->data + f->n);
        const char *e = moy_json_value(m, f->data + f->n, 1u);
        return e != NULL && *m == '{' && info_state(j, info, m, e, &s) == 0 ? state_crc(&s)
               : UNTOLD;
    }
    return !info && state_of(j, f->file, f->data, f->n, &s) == 0 ? state_crc(&s) : UNTOLD;
}

// main.py as the blocks made it is no step of its own but the program's: the
// step blocks.json stands at, 0 where that is no newer than main.py's.
static uint32_t code_step(jr_t *j, const char *file) {
    const jent_t *prev, *next, *b, *m;
    const cur_t *bc = cursor_of(j, BLOCKS, sizeof BLOCKS - 1u);
    const cur_t *mc = cursor_of(j, file, strlen(file));
    if (strcmp(file, "main.py") != 0 || bc == NULL || mc == NULL) {
        return 0;
    }
    b = at_cursor(j, bc, &prev, &next);
    m = at_cursor(j, mc, &prev, &next);
    return b != NULL && m != NULL && b->step > m->step ? (uint32_t)b->step : 0;
}

// `file` stands at its state now: at the entry that says it where a position
// lies behind others (an undo or a redo the power cut), so none of them goes,
// else at a new one, which cuts what lies ahead of `set` too.
static int follow(jr_t *j, const char *file, int sound, const char *const *set, size_t nset,
                  int64_t ts) {
    moy_jstep_t st = { .ts = ts, .at = -1, .set = set, .nset = nset };
    state_t s;
    moy_buf_t b;
    int rc = state_now(j, file, sound, &b, &s);
    if (rc == 0) {
        size_t fn = strlen(file);
        cur_t *c = cursor_of(j, file, fn);
        const jent_t *prev, *next = NULL, *to = NULL;
        const jent_t *now = c != NULL ? at_cursor(j, c, &prev, &next) : NULL;
        if (next != NULL && now != NULL && !same_state(j, now, &s)) {
            for (size_t k = 0; k < j->n && (to == NULL || to->seq < c->seq); k++) {
                if (of_file(&j->e[k], file, fn) && same_state(j, &j->e[k], &s)) {
                    to = &j->e[k];
                }
            }
        }
        if (to != NULL) {
            c->seq = to->seq;
            rc = write_cursors(j);
        } else {
            s.base = 1;
            st.step = code_step(j, file);
            rc = commit(j, file, &s, &st);
        }
    }
    moy_buf_free(&b);
    return rc == MOY_FS_NONE ? 0 : rc;  // there and not to be read: nothing said of it
}

// Whether `file` stands as step `at` left it: an entry undone is newer than its
// position, and no newer than a step another file took since.
static int as_step(jr_t *j, const char *file, int64_t at) {
    const cur_t *c = cursor_of(j, file, strlen(file));
    cur_t to = { .file = file, .file_n = strlen(file), .seq = c != NULL ? c->seq : 0 };
    const jent_t *prev, *next;
    return c == NULL || at_cursor(j, c, &prev, &next) == NULL || !stand_at(j, &to, at);
}

int moy_journal_base(const char *cart, const char *const *files, size_t nfiles,
                     size_t sounds, const char *const *set, size_t nset, int mark,
                     const moy_jfile_t *what, int64_t ts, uint32_t *step) {
    jr_t j;
    *step = 0;
    int rc = load(&j, cart);
    for (size_t i = 0; i < nfiles + nset && rc == 0; i++) {
        const char *f = i < nfiles ? files[i] : set[i - nfiles];
        rc = i < nfiles ? follow(&j, f, i >= nfiles - sounds, NULL, 0, ts) : 0;
        const cur_t *c = cursor_of(&j, f, strlen(f));
        for (size_t k = 0; c != NULL && k < j.n; k++) {
            if (j.e[k].seq == c->seq && (uint32_t)j.e[k].step > *step) {
                *step = (uint32_t)j.e[k].step;
            }
        }
    }
    // what was undone in one of them before that step is a branch the save leaves
    for (size_t i = 0; set != NULL && i < nfiles + nset && rc == 0; i++) {
        const char *f = i < nfiles ? files[i] : set[i - nfiles];
        if (!as_step(&j, f, *step) && cut_ahead(&j, f, NULL, 0)) {
            rc = settle(&j);
        }
    }
    if (rc == 0 && !mark) {
        rc = supersede(&j, files, nfiles);
    } else if (rc == 0) {
        char *p = moy_arena_join(&j.a, j.jdir, MARK);
        int64_t *crc = what == NULL ? NULL : moy_arena_alloc(&j.a, (nfiles + 1u) * sizeof *crc);
        for (size_t i = 0; crc != NULL && i < nfiles; i++) {
            crc[i] = begun(&j, &what[i], i >= nfiles - sounds);
        }
        rc = p == NULL || (what != NULL && crc == NULL) ? MOY_ENOMEM
             : put_mark(&j, files, nfiles, NULL, j.n ? j.e[j.n - 1u].seq : 0, crc,
                        moy_fs_exists(p));
    }
    moy_arena_free(&j.a);
    return rc;
}

int moy_journal_follow(const char *cart, const char *const *files, size_t nfiles, int64_t ts) {
    jr_t j;
    int rc = load(&j, cart), made = -1;
    char *p = rc == 0 ? moy_arena_join(&j.a, j.jdir, MARK) : NULL;
    size_t n = p != NULL && !moy_fs_exists(p) ? j.nc : 0;       // marked: recover's to put right
    const char **all = n ? moy_arena_alloc(&j.a, n * sizeof *all) : NULL;
    for (size_t i = 0; i < n && rc == 0; i++) {
        rc = all == NULL || (all[i] = moy_arena_dup(&j.a, j.c[i].file, j.c[i].file_n)) == NULL
             ? MOY_ENOMEM : 0;
    }
    for (size_t i = 0; i < n && rc == 0; i++) {
        const char *f = all[i];
        const jent_t *prev, *next, *now = at_cursor(&j, &j.c[i], &prev, &next);
        if (now == NULL || of_manifest(f, strlen(f))
                   || !in_files(f, strlen(f), files, nfiles)) {
            continue;
        } else if (now->kind == K_HELD) {
            char *kept = moy_arena_join(&j.a, j.jdir, now->snap);
            char *live = moy_arena_join(&j.a, cart, f);
            if (kept == NULL || live == NULL) {
                rc = MOY_ENOMEM;
            } else if (!moy_fs_exists(kept)) {
                continue;               // its bytes are the cart's file
            } else {
                rc = moy_fs_exists(live) ? follow(&j, f, 1, all, n, ts)
                     : moy_fs_rename(kept, live);
            }
        } else if (strcmp(f, "main.py") == 0
                   && (made = made < 0 ? graduated(&j) == 0 : made) != 0) {
            continue;                   // the blocks make it
        } else {
            int sound = 0;
            for (size_t k = 0; k < j.n && !sound; k++) {
                sound = of_file(&j.e[k], f, strlen(f)) && j.e[k].kind == K_HELD;
            }
            rc = follow(&j, f, sound, all, n, ts);
        }
        moy_store_yield();
    }
    moy_arena_free(&j.a);
    return rc;
}

int moy_journal_done(const char *cart) {
    jr_t j;
    int rc = jr_open(&j, cart);
    if (rc == 0) {
        rc = unmark(&j);
    }
    moy_arena_free(&j.a);
    return rc;
}

// The save of `f` is a step of its own: `supersede`.
static int alone(const char *cart, const moy_jfile_t *f, size_t n) {
    const char *names[MOY_JSAVE_FILES];
    jr_t j;
    int rc = jr_open(&j, cart);
    for (size_t i = 0; i < n && rc == 0; i += MOY_JSAVE_FILES) {
        size_t k = 0;
        for (; k < MOY_JSAVE_FILES && i + k < n; k++) {
            names[k] = f[i + k].file;
        }
        rc = supersede(&j, names, k);
    }
    moy_arena_free(&j.a);
    return rc;
}

// moy_fs_publish, the store let go in the middle.
static int publish(const char *p, const moy_jfile_t *f) {
    int rc = moy_fs_publish_bak(p, f->data, f->n);
    moy_store_yield();
    return rc == 0 ? moy_fs_publish_mark(p, f->data, f->n) : rc;
}

int moy_journal_save(const char *cart, const moy_jfile_t *f, size_t n, int how,
                     moy_jstep_t *st, uint32_t *opened) {
    int rc = 0;
    *opened = 0;
    st->seq = 0;
    if (how & MOY_JSAVE_GO) {
        moy_buf_t said;
        rc = moy_journal_walk(cart, MOY_JOURNAL_GO, st->set, st->nset, st->at, &said);
        if (rc == 1) {
            moy_buf_free(&said);
            moy_store_yield();
            return moy_journal_done(cart);
        }
        return -rc;
    }
    if (n == 0 && (how & MOY_JSAVE_DONE)) {
        return moy_journal_done(cart);  // of a step its group's saves made
    }
    moy_arena_t a = { 0 };
    if (how & (MOY_JSAVE_BASE | MOY_JSAVE_MARK)) {
        const char *names[MOY_JSAVE_FILES];
        moy_jfile_t *what = moy_arena_alloc(&a, MOY_JSAVE_FILES * sizeof *what);
        size_t k = 0;
        if (what == NULL) {
            return MOY_ENOMEM;
        }
        for (size_t i = 0; i < n && k < MOY_JSAVE_FILES; i++) {
            if (!f[i].step) {
                continue;
            }
            what[k] = f[i];
            if (strcmp(f[i].file, LEVELS) == 0) {
                what[k].data = NULL;
                for (size_t q = 0; q < n; q++) {
                    if (strcmp(f[q].file, INFO) == 0) {
                        what[k].data = f[q].data;
                        what[k].n = f[q].n;
                    }
                }
            }
            names[k++] = f[i].file;
        }
        // (a save over a step of its own leaves what it has undone where it is)
        int first = (how & MOY_JSAVE_BASE) && st->at < 0;
        moy_journal_base(cart, names, k, 0, !first ? NULL : st->set != NULL ? st->set : names,
                         first ? st->nset : 0, (how & MOY_JSAVE_MARK) != 0, what, st->ts, opened);
        moy_store_yield();
    }
    if (!(how & MOY_JSAVE_MARK)) {
        rc = alone(cart, f, n);
        moy_store_yield();
    }
    for (size_t i = 0; i < n && rc == 0; i++) {
        if (strcmp(f[i].file, LEVELS) == 0) {
            continue;                   // the manifest's list, written with the manifest
        }
        const char *p = moy_arena_join(&a, cart, f[i].file), *dir = strrchr(f[i].file, '/');
        if (p == NULL) {
            rc = MOY_ENOMEM;
        } else if (f[i].data == NULL) {
            moy_fs_forget_bak(p);
            rc = moy_fs_remove(p);
            rc = rc == MOY_ENOENT ? 0 : rc;
        } else {
            rc = publish(p, &f[i]);
            const char *d = rc == MOY_ENOENT && dir != NULL
                            ? moy_arena_dup(&a, f[i].file, (size_t)(dir - f[i].file)) : NULL;
            d = d != NULL ? moy_arena_join(&a, cart, d) : NULL;
            if (d != NULL) {            // the first file of its folder
                moy_fs_mkdir(d);
                rc = publish(p, &f[i]);
            }
        }
        moy_store_yield();
    }
    moy_arena_free(&a);
    int steps = 0;
    for (size_t i = 0; i < n; i++) {
        steps |= f[i].step;
    }
    if (rc != 0 || !steps) {
        return rc;
    }
    // The undo's part never fails the save.
    jr_t j;
    uint32_t first = 0;
    int jrc = load(&j, cart);
    j.hold = 1;
    j.tail = moy_sb_grown(&STORE_MEM);
    for (size_t i = 0; i < n && jrc == 0; i++) {
        state_t s;
        moy_store_yield();
        if (f[i].step && (jrc = state_of(&j, f[i].file, f[i].data, f[i].n, &s)) == 0) {
            jrc = commit(&j, f[i].file, &s, st);
            first = first != 0 ? first : st->seq;
        }
    }
    int frc = flush(&j);
    moy_arena_free(&j.a);
    st->seq = jrc == 0 && frc == 0 ? first : 0;
    if (how & MOY_JSAVE_DONE) {
        moy_store_yield();
        moy_journal_done(cart);
    }
    return 0;
}

// Whether the file of `c` is what mark `t`..`te` found or what its save was to
// make of it, 0 where it is neither: something saved it since. 1 too where it
// cannot be read, for a recording that is not there (one being moved), and with
// no word of what it was to be, for any state the journal has. Less than 0: no
// room to tell.
static int ours(jr_t *j, const cur_t *c, const char *t, const char *te) {
    const char *f = moy_arena_dup(&j->a, c->file, c->file_n);
    int64_t to, crc;
    int sound = 0;
    state_t s;
    moy_buf_t b;
    for (size_t k = 0; k < j->n && !sound; k++) {
        sound = of_file(&j->e[k], c->file, c->file_n) && j->e[k].kind == K_HELD;
    }
    int rc = f == NULL ? MOY_ENOMEM : state_now(j, f, sound, &b, &s);
    if (rc != 0) {
        return rc == MOY_ENOMEM ? -rc : 1;
    }
    int yes = sound && s.kind == K_ABSENT;
    for (const char *at = t; !yes && (at = in_mark(at, te, c->file, c->file_n, &to, &crc)) != NULL;) {
        yes = crc != UNTOLD && crc == state_crc(&s);
        for (size_t k = 0; k < j->n && !yes; k++) {
            const jent_t *e = &j->e[k];
            yes = e->line != NULL && of_file(e, c->file, c->file_n)
                  && (crc == UNTOLD || e->seq <= to) && same_state(j, e, &s);
        }
    }
    moy_buf_free(&b);
    return yes;
}

int moy_journal_recover(const char *cart, moy_buf_t *out) {
    jr_t j;
    int rc = jr_open(&j, cart), did = 0;
    char *p = rc == 0 ? moy_arena_join(&j.a, j.jdir, MARK) : NULL;
    moy_buf_t b = { NULL, 0 };
    if (p == NULL || !moy_fs_exists(p)) {
        moy_arena_free(&j.a);
        return -rc;
    }
    rc = load_entries(&j);
    rc = rc == 0 ? load_cursors(&j) : rc;
    if (rc == 0 && moy_fs_read_file(p, (size_t)-1, &b) == 0 && b.n != 0) {
        size_t n = 0;
        int64_t crc;
        int cut = 1;
        move_t *m = moy_arena_alloc(&j.a, (j.nc + 1u) * sizeof(move_t));
        rc = m == NULL ? MOY_ENOMEM : 0;
        for (size_t i = 0; i < j.nc && rc == 0 && cut == 1; i++) {
            const cur_t *c = &j.c[i];
            if (in_mark(b.p, b.p + b.n, c->file, c->file_n, &m->back, &crc) != NULL) {
                cut = ours(&j, c, b.p, b.p + b.n);
            }
        }
        rc = cut < 0 ? -cut : rc;
        for (size_t i = 0; i < j.nc && rc == 0 && cut == 1; i++) {
            cur_t *c = &j.c[i];
            const jent_t *prev, *next;
            move_t *x = &m[n];
            memset(x, 0, sizeof *x);
            x->c = c;
            x->from = x->to = at_cursor(&j, c, &prev, &next);
            x->cut = 1;
            if (x->to == NULL
                || in_mark(b.p, b.p + b.n, c->file, c->file_n, &x->back, &crc) == NULL) {
                continue;
            }
            // its position, or where the unfinished save has moved it, the last before that save
            for (size_t q = 0; x->back >= 0 && c->seq > x->back && q < j.n; q++) {
                if (of_file(&j.e[q], c->file, c->file_n) && j.e[q].seq <= x->back) {
                    x->to = &j.e[q];
                }
            }
            x->live = moy_arena_join(&j.a, cart, c->file);
            if (x->live == NULL) {
                rc = MOY_ENOMEM;
            } else if (x->to->kind != K_SNAP || read_snap(&j, x->to, &x->b) == 0) {
                n++;
            }
        }
        for (size_t i = 0; i < n && rc == 0; i++) {
            rc = put_move(&j, &m[i]);
        }
        if (rc == 0 && cut == 1) {
            rc = say_moves(m, n, NULL, 1, -1, out);
            did = rc == 0;
        }
        for (size_t i = 0; i < n && rc == 0; i++) {     // an unfinished save's entries go
            m[i].c->seq = m[i].to->seq;
            apply_grad(&j, m[i].to);
            for (size_t k = 0; m[i].back >= 0 && k < j.n; k++) {
                if (j.e[k].seq > m[i].back && of_file(&j.e[k], m[i].c->file, m[i].c->file_n)) {
                    j.e[k].line = NULL;
                }
            }
        }
        rc = rc == 0 && cut == 1 ? settle(&j) : rc;
        for (size_t i = 0; i < n; i++) {
            moy_buf_free(&m[i].b);
        }
    }
    if (rc == 0 && !did) {
        rc = unmark(&j);
    }
    moy_buf_free(&b);
    moy_arena_free(&j.a);
    return rc ? -rc : did;
}

int moy_journal_sound(const char *cart, const char *file, const void *data, size_t n,
                      moy_jstep_t *st) {
    jr_t j;
    state_t s;
    st->seq = 0;
    int rc = load(&j, cart), gone = 0;
    char *live = rc == 0 ? moy_arena_join(&j.a, cart, file) : NULL;
    if (rc == 0 && live == NULL) {
        rc = MOY_ENOMEM;
    }
    size_t fn = strlen(file);
    if (rc == 0) {
        cur_t *c = cursor_of(&j, file, fn);
        const jent_t *prev, *next, *was = c != NULL ? at_cursor(&j, c, &prev, &next) : NULL;
        memset(&s, 0, sizeof s);
        s.grad = -1;
        s.kind = data != NULL ? K_HELD : K_ABSENT;
        s.len = (uint32_t)n;
        s.crc = data != NULL ? moy_fs_crc32(0, data, n) : 0;
        if (was != NULL && st->at >= 0 && stand_at(&j, c, st->at)) {
            const jent_t *now = at_cursor(&j, c, &prev, &next);
            rc = leave(&j, was, file, fn, live);
            if (rc == MOY_FS_NONE) {
                rc = moy_fs_remove(live);
            }
            if (rc == 0 && now->kind == K_HELD) {
                rc = enter(&j, now, live, &gone);
            }
            if (rc == 0) {
                rc = write_cursors(&j);
            }
            was = now;
        }
        if (rc == 0 && (was == NULL || !same_state(&j, was, &s))) {
            rc = leave(&j, was, file, fn, live);
            if (rc == 0 || rc == MOY_FS_NONE) {
                rc = data != NULL ? moy_fs_write_bytes(live, data, n)
                     : moy_fs_exists(live) ? moy_fs_remove(live) : 0;
            }
            st->at = -1;
            if (rc == 0) {
                rc = commit(&j, file, &s, st);
            }
        } else if (rc == 0 && data != NULL && !moy_fs_exists(live)) {
            rc = moy_fs_write_bytes(live, data, n);
        }
        share(&j);
    }
    moy_arena_free(&j.a);
    return rc;
}

// -- #136: the timeline's reads ----------------------------------------------------------

int moy_journal_list(const char *cart, const char *file, moy_jent_fn fn,
                     void *ctx) {
    jr_t j;
    int rc = jr_open(&j, cart);
    if (rc == 0) {
        rc = load_entries(&j);
    }
    for (size_t k = 0; rc == 0 && k < j.n; k++) {
        const jent_t *e = &j.e[k];
        if (file != NULL && !same_name(e->file, e->file_n, file, strlen(file))) {
            continue;
        }
        rc = fn(ctx, (uint32_t)e->seq, e->line, (size_t)(e->line_e - e->line));
    }
    moy_arena_free(&j.a);
    return rc;
}

static const jent_t *by_seq(const jr_t *j, uint32_t seq) {
    for (size_t k = 0; k < j->n; k++) {
        if (j->e[k].seq == (int64_t)seq) {
            return &j->e[k];
        }
    }
    return NULL;
}

int moy_journal_snap(const char *cart, uint32_t seq, moy_buf_t *out) {
    jr_t j;
    out->p = NULL;
    out->n = 0;
    int rc = jr_open(&j, cart);
    if (rc == 0) {
        rc = load_entries(&j);
    }
    const jent_t *e = rc == 0 ? by_seq(&j, seq) : NULL;
    if (rc == 0) {
        rc = e != NULL && e->kind == K_SNAP ? read_snap(&j, e, out) : MOY_FS_NONE;
    }
    moy_arena_free(&j.a);
    return rc;
}

int moy_journal_restore(const char *cart, uint32_t seq, int64_t ts,
                        uint32_t *seq_out) {
    jr_t j;
    *seq_out = 0;
    int rc = load(&j, cart);
    const jent_t *e = rc == 0 ? by_seq(&j, seq) : NULL;
    moy_buf_t b = { NULL, 0 };
    if (rc == 0) {
        rc = e != NULL && e->kind == K_SNAP ? read_snap(&j, e, &b) : MOY_FS_NONE;
    }
    char *live = rc == 0 ? moy_arena_join(&j.a, cart, e->file) : NULL;
    if (rc == 0 && live == NULL) {
        rc = MOY_ENOMEM;
    }
    if (rc == 0) {
        rc = moy_fs_publish(live, b.p, b.n);
    }
    if (rc == 0) {
        moy_jstep_t st = { .ts = ts, .at = -1 };
        state_t s;
        rc = state_of(&j, e->file, b.p, b.n, &s);
        if (rc == 0) {
            rc = commit(&j, e->file, &s, &st);
        }
        *seq_out = st.seq;
    }
    moy_buf_free(&b);
    moy_arena_free(&j.a);
    return rc;
}
