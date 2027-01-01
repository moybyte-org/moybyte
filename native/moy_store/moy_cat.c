// The catalogue (moy_cat.h has the contract; runtime/carts/moy_carts.py's
// `entry` and `load` document what a cart reads as).

#include "moy_cold.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_codec.h"
#include "moy_arena.h"
#include "moy_cat.h"
#include "moy_json.h"
#include "moy_load.h"

#define SHEET "sprites.moygfx"
#define SCENES "scenes"
#define SCENE_EXT ".moyscene"
#define MANIFEST "manifest.json"

// -- an entry's memory: moy_arena ---------------------------------------------------

typedef moy_arena_t arena_t;
#define aalloc moy_arena_alloc
#define adup moy_arena_dup
#define ajoin moy_arena_join
#define afree moy_arena_free

// -- a folder's listing ---------------------------------------------------------------

typedef struct {
    const char *name;
    size_t n;
    uint8_t dir;
    uint32_t size;
} ent_t;

typedef struct {
    arena_t *a;
    ent_t *e;
    size_t len, cap;
} lst_t;

static int lst_add(void *ctx, const char *name, size_t n, int is_dir,
                   uint32_t size) {
    lst_t *l = ctx;
    if (l->len == l->cap) {
        size_t cap = l->cap ? l->cap * 2u : 16u;
        ent_t *e = aalloc(l->a, cap * sizeof(ent_t));
        if (e == NULL) {
            return MOY_ENOMEM;
        }
        if (l->len) {
            memcpy(e, l->e, l->len * sizeof(ent_t));
        }
        l->e = e;
        l->cap = cap;
    }
    const char *d = adup(l->a, name, n);
    if (d == NULL) {
        return MOY_ENOMEM;
    }
    l->e[l->len++] = (ent_t){ d, n, (uint8_t)(is_dir != 0), size };
    return 0;
}

static int ascii_lower(int c) {
    return c >= 'A' && c <= 'Z' ? c + 32 : c;
}

static const ent_t *lst_exact(const lst_t *l, const char *name, size_t n) {
    for (size_t i = 0; i < l->len; i++) {
        if (l->e[i].n == n && memcmp(l->e[i].name, name, n) == 0) {
            return &l->e[i];
        }
    }
    return NULL;
}

static int lst_fold(const lst_t *l, const char *name, size_t n) {
    for (size_t i = 0; i < l->len; i++) {
        if (l->e[i].n != n) {
            continue;
        }
        size_t k = 0;
        while (k < n && ascii_lower((unsigned char)l->e[i].name[k])
                        == ascii_lower((unsigned char)name[k])) {
            k++;
        }
        if (k == n) {
            return 1;
        }
    }
    return 0;
}

int moy_cat_plain(const char *name, size_t n) {
    if (n == 0 || name[0] == '.' || name[0] == ' ' || name[n - 1u] == '.'
        || name[n - 1u] == ' ') {
        return 0;
    }
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)name[i];
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
              || (c >= '0' && c <= '9') || c == '_' || c == '-' || c == '.')) {
            return 0;
        }
    }
    return 1;
}

// One byte of a name the caller sizes: written while it fits beside the NUL.
static size_t put(char *out, size_t cap, size_t k, char c) {
    if (k + 1u < cap) {
        out[k] = c;
    }
    return k + 1u;
}

static size_t put_str(char *out, size_t cap, size_t k, const char *s) {
    for (; *s; s++) {
        k = put(out, cap, k, *s);
    }
    return k;
}

// A name's slug (moy_store_base.slug) put at `k`: letters lower-cased, digits
// kept, a space, '-' or '_' as '_', anything else dropped, and "cart" for a
// name left empty.
static size_t put_slug(const char *s, size_t n, char *out, size_t cap, size_t k) {
    size_t start = k;
    for (size_t i = 0; i < n; i++) {
        unsigned char u = (unsigned char)s[i];
        if (u >= 'A' && u <= 'Z') {
            k = put(out, cap, k, (char)(u + 32));
        } else if ((u >= 'a' && u <= 'z') || (u >= '0' && u <= '9')) {
            k = put(out, cap, k, (char)u);
        } else if (u == ' ' || u == '-' || u == '_') {
            k = put(out, cap, k, '_');
        }
    }
    return k == start ? put_str(out, cap, k, "cart") : k;
}

size_t moy_cat_folder(const char *title, size_t n, const char *ns, char *out,
                      size_t cap) {
    size_t k = 0;
    if (ns != NULL && ns[0]) {
        k = put(out, cap, put_slug(ns, strlen(ns), out, cap, k), '.');
    }
    k = put_str(out, cap, put_slug(title, n, out, cap, k), MOY_CAT_EXT);
    if (cap) {
        out[k < cap ? k : cap - 1u] = 0;
    }
    return k;
}

// `_absent`: the listing proves `name` is not in its folder.
static int absent(const lst_t *l, const char *name) {
    size_t n = strlen(name);
    if (l == NULL || lst_exact(l, name, n) != NULL || lst_fold(l, name, n)) {
        return 0;
    }
    return moy_cat_plain(name, n);
}

// -- reading a folder -------------------------------------------------------------

typedef struct {
    arena_t a;
    moy_vol_here_t *here;       // NULL: every read is by full path
    const char *path;           // the folder, absolute
    const lst_t *lst;           // NULL when the folder would not list
    const char **sib;           // the scan's: the store's cart folders, else NULL
    const size_t *sib_n;
    size_t sibs;
    int lean;                   // load: a Lua cart's scripts, the sheet, the map, the
                                // flags, the scenes' texts and the sounds left unread
} rd_t;

// `name` in the folder: its path to open, and the volume it is on.
static int at(rd_t *r, const char *name, moy_vol_t *v, const char **rest) {
    if (r->here != NULL) {
        *v = r->here->v;
        *rest = moy_vol_here_name(r->here, name);
        return *rest == NULL ? MOY_ENOMEM : 0;
    }
    char *full = ajoin(&r->a, r->path, name);
    if (full == NULL) {
        return MOY_ENOMEM;
    }
    return moy_vol_at(full, v, rest);
}

// Whether `copy`, a compiled copy of the Python main `main`, names main as it
// stands: its trailer (moy_load.h, MOY_MPY_TRAILER) holds main's length and
// crc32, which main is read for a piece at a time, never whole. Its flags
// into `flags`. Any doubt is no: main's text is then what runs.
static uint32_t le32(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static int has(rd_t *r, const char *name);

static int copy_current(rd_t *r, const char *main, const char *copy, uint32_t *flags) {
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f;
    uint8_t buf[256];
    uint32_t n = 0;
    size_t got = 0;
    if (!has(r, copy) || at(r, copy, &v, &rest) != 0
        || moy_vol_open(&v, rest, MOY_VOL_READ, &f) != 0) {
        return 0;
    }
    int ok = moy_vol_size(f, &n) == 0 && n > MOY_MPY_TRAILER
             && moy_vol_seek(f, n - MOY_MPY_TRAILER) == 0
             && moy_vol_read(f, buf, MOY_MPY_TRAILER, &got) == 0 && got == MOY_MPY_TRAILER
             && memcmp(buf + 12, MOY_MPY_MAGIC, 4u) == 0;
    moy_vol_close(f);
    if (!ok) {
        return 0;
    }
    uint32_t want_n = le32(buf), want_crc = le32(buf + 4);
    *flags = le32(buf + 8);
    if (at(r, main, &v, &rest) != 0 || moy_vol_open(&v, rest, MOY_VOL_READ, &f) != 0) {
        return 0;
    }
    uint32_t crc = 0, total = 0;
    ok = moy_vol_size(f, &n) == 0 && n == want_n;
    while (ok) {
        if (moy_vol_read(f, buf, sizeof buf, &got) != 0) {
            ok = 0;
        } else if (got == 0) {
            break;
        } else {
            crc = moy_fs_crc32(crc, buf, got);
            total += (uint32_t)got;
        }
    }
    moy_vol_close(f);
    return ok && total == want_n && crc == want_crc;
}

// `_has`: the listing's answer, or a lookup when it cannot say.
static int has(rd_t *r, const char *name) {
    if (r->lst != NULL && lst_exact(r->lst, name, strlen(name)) != NULL) {
        return 1;
    }
    if (absent(r->lst, name)) {
        return 0;
    }
    moy_vol_t v;
    const char *rest;
    moy_vol_stat_t st;
    return at(r, name, &v, &rest) == 0 && moy_vol_stat(&v, rest, &st) == 0;
}

static const char *errno_name(int e) {
    switch (e) {
        case 1: return "EPERM";
        case 2: return "ENOENT";
        case 5: return "EIO";
        case 9: return "EBADF";
        case 12: return "ENOMEM";
        case 13: return "EACCES";
        case 17: return "EEXIST";
        case 19: return "ENODEV";
        case 21: return "EISDIR";
        case 22: return "EINVAL";
        case 28: return "ENOSPC";
        case 30: return "EROFS";
        default: return NULL;
    }
}

// The title a folder's own name gives a cart whose manifest cannot say.
static size_t project_title(const char *path, const char **name) {
    const char *s = strrchr(path, '/'), *b = strrchr(path, '\\');
    if (b != NULL && (s == NULL || b > s)) {
        s = b;
    }
    const char *nm = s != NULL ? s + 1 : path;
    size_t n = strlen(nm);
    if (n >= 4u && memcmp(nm + n - 4u, MOY_CAT_EXT, 4u) == 0) {
        *name = nm;
        return n - 4u;
    }
    if (n == 0) {
        *name = "cart";
        return 4u;
    }
    *name = nm;
    return n;
}

static moy_cat_json_t field(const char *man, const char *end, const char *key) {
    moy_cat_json_t f = { NULL, NULL };
    if (!moy_json_get(man, end, key, &f.v, &f.e)) {
        f.v = f.e = NULL;
    }
    return f;
}

// A field of the manifest's "moybyte" object, where Moybyte's own fields
// live (moy_store_base.VENDOR_KEY); absent when there is no such object.
static moy_cat_json_t vfield(const char *man, const char *end, const char *key) {
    moy_cat_json_t v = field(man, end, "moybyte");
    if (v.v == NULL || *v.v != '{') {
        moy_cat_json_t none = { NULL, NULL };
        return none;
    }
    return field(v.v, v.e, key);
}

// One of those whose value begins with `kind`: any other is as absent, since
// what reads the entry goes through it as that kind.
static moy_cat_json_t vkind(const char *man, const char *end, const char *key, char kind) {
    moy_cat_json_t f = vfield(man, end, key);
    if (f.v != NULL && *f.v != kind) {
        f.v = f.e = NULL;
    }
    return f;
}

// A cart id as SPEC.md 3.1 spells it (moy_store_base.is_cart_id): two parts
// of a-z, 0-9 and _ joined by one dot.
static int is_cart_id(const char *s, size_t n) {
    size_t dot = 0, dots = 0;
    for (size_t i = 0; i < n; i++) {
        char ch = s[i];
        if (ch == '.') {
            dot = i;
            dots++;
        } else if (!((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '_')) {
            return 0;
        }
    }
    return dots == 1u && dot > 0u && dot + 1u < n;
}

// Whether a cart id may name the cart in folder `r->path` (moy_store_base.id_in_folder):
// the folder `<id>.moy` owns `<id>`, so an id names a cart in another folder
// only where no folder of the store is named for it, and one in the
// built-ins' namespace never does. A cart copied in under another app's id
// shares none of its grant, prefs or consent. A scan asks its listing of the
// store's folders; one folder read alone looks the owner up.
#define BUILTIN_NS "moybyte."
static int id_may_name(rd_t *r, const char *id, size_t n, const char *folder, size_t fn) {
    if (fn >= 4u && memcmp(folder + fn - 4u, MOY_CAT_EXT, 4u) == 0) {
        fn -= 4u;
    }
    if (fn == n && memcmp(id, folder, n) == 0) {
        return 1;
    }
    size_t ns = sizeof BUILTIN_NS - 1u;
    if (n >= ns && memcmp(id, BUILTIN_NS, ns) == 0) {
        return 0;
    }
    if (r->sib != NULL) {
        for (size_t i = 0; i < r->sibs; i++) {
            if (r->sib_n[i] == n + 4u && memcmp(r->sib[i], id, n) == 0
                && memcmp(r->sib[i] + n, MOY_CAT_EXT, 4u) == 0) {
                return 0;
            }
        }
        return 1;
    }
    size_t dir = (size_t)(folder - r->path);
    if (dir == 0u) {
        return 1;               // a bare folder name, in no store
    }
    char *owner = aalloc(&r->a, dir + n + 5u);
    if (owner == NULL) {
        return 0;
    }
    memcpy(owner, r->path, dir);
    memcpy(owner + dir, id, n);
    memcpy(owner + dir + n, MOY_CAT_EXT, 5u);
    moy_vol_t v;
    const char *rest;
    moy_vol_stat_t st;
    return !(moy_vol_at(owner, &v, &rest) == 0 && moy_vol_stat(&v, rest, &st) == 0
             && st.is_dir);
}

static int is_str(moy_cat_json_t f, const char *s) {
    return f.v != NULL && *f.v == '"' && moy_json_str_is(f.v, f.e, s, strlen(s));
}

// Whether `e` runs on runtime `rt` as its cart dict names it (modmoy_store.c's
// entry_dict): the manifest's "runtime", else "lua" for a spec cart and
// "python" for any other.
static int runtime_is(const moy_cat_entry_t *e, const char *rt) {
    if (e->runtime.v != NULL) {
        return is_str(e->runtime, rt);
    }
    return strcmp(rt, e->spec ? "lua" : "python") == 0;
}

// SPEC.md 13's `format`: "moy-" and a level, a decimal integer from 1 with no
// sign and no leading zero. A cart at any level is a spec cart; the Player
// compares the level with the console's (player_fit.FORMAT_LEVEL).
static int is_moy_format(moy_cat_json_t f) {
    if (f.v == NULL || *f.v != '"' || f.e - f.v < 7 || strncmp(f.v + 1, "moy-", 4) != 0) {
        return 0;
    }
    const char *p = f.v + 5, *end = f.e - 1;
    if (*p < '1' || *p > '9') {
        return 0;
    }
    while (p < end && *p >= '0' && *p <= '9') {
        p++;
    }
    return p == end;
}

// A string field decoded into the arena; NULL when it is not a string.
static char *str_of(arena_t *a, moy_cat_json_t f, size_t *n) {
    if (f.v == NULL || *f.v != '"') {
        return NULL;
    }
    size_t k = moy_json_strlen(f.v, f.e);
    char *d = aalloc(a, k + 1u);
    if (d != NULL) {
        *n = moy_json_str(f.v, f.e, d);
        d[*n] = 0;
    }
    return d;
}

// SPEC.md 3.7's genres, closed: runtime/carts/cart_listing.py's GENRES.
static const char *const genres[] = {
    "action", "adventure", "arcade", "music", "platformer", "puzzle",
    "racing", "rpg", "shooter", "sports", "strategy", "toy",
};

// cart_listing.description: the text, its first MOY_CAT_DESC_MAX bytes ending
// on a character boundary, control characters spaces, the ends trimmed of
// spaces; none for a value that is not a string or holds only spaces.
static void norm_desc(arena_t *a, moy_cat_json_t f, moy_cat_entry_t *e) {
    size_t n = 0;
    char *d = str_of(a, f, &n);
    if (d == NULL) {
        return;
    }
    if (n > MOY_CAT_DESC_MAX) {
        n = MOY_CAT_DESC_MAX;
        while (n > 0 && ((uint8_t)d[n] & 0xC0u) == 0x80u) {
            n--;
        }
    }
    for (size_t i = 0; i < n; i++) {
        if ((uint8_t)d[i] < 32u || d[i] == 127) {
            d[i] = ' ';
        }
    }
    size_t lo = 0;
    while (lo < n && d[lo] == ' ') {
        lo++;
    }
    while (n > lo && d[n - 1u] == ' ') {
        n--;
    }
    if (n > lo) {
        e->desc = d + lo;
        e->desc_n = n - lo;
    }
}

// cart_listing.genre: the name in `genres` the value is exactly, else none.
static void norm_genre(moy_cat_json_t f, moy_cat_entry_t *e) {
    for (size_t i = 0; i < sizeof genres / sizeof genres[0]; i++) {
        if (is_str(f, genres[i])) {
            e->genre = genres[i];
            return;
        }
    }
}

// cart_listing.tags: of the first MOY_CAT_TAGS_MAX entries, the ones that are
// 1-16 of a-z, 0-9 and '-', each once, in order.
static void norm_tags(moy_cat_json_t f, moy_cat_entry_t *e) {
    if (f.v == NULL || *f.v != '[') {
        return;
    }
    moy_json_iter_t it;
    const char *x, *xe;
    size_t seen = 0;
    moy_json_iter(&it, f.v, f.e);
    while (seen < MOY_CAT_TAGS_MAX && moy_json_next(&it, NULL, NULL, &x, &xe)) {
        seen++;
        if (*x != '"') {
            continue;
        }
        size_t k = moy_json_strlen(x, xe);
        if (k < 1u || k > MOY_CAT_TAG_MAX) {
            continue;
        }
        char t[MOY_CAT_TAG_MAX + 1];
        size_t n = moy_json_str(x, xe, t);
        t[n] = 0;
        int ok = n >= 1u && n <= MOY_CAT_TAG_MAX;
        for (size_t i = 0; ok && i < n; i++) {
            ok = (t[i] >= 'a' && t[i] <= 'z') || (t[i] >= '0' && t[i] <= '9')
                 || t[i] == '-';
        }
        for (size_t i = 0; ok && i < e->tags_n; i++) {
            ok = strcmp(e->tags[i], t) != 0;
        }
        if (ok) {
            memcpy(e->tags[e->tags_n++], t, n + 1u);
        }
    }
}

// A manifest "icon" (SPEC.md 3.4: a bare tile id, or [tile, w, h] of at most
// 4x4 tiles) normalised: 1 and (tile, w, h), or 0 when absent, malformed or
// out of range -- an icon is cosmetic, so a bad one costs the picture only.
static int norm_icon(moy_cat_json_t f, int64_t out[3]) {
    if (f.v == NULL) {
        return 0;
    }
    int k = moy_json_kind(f.v, f.e);
    if (k == MOY_JSON_INT) {
        int64_t n;
        if (moy_json_int(f.v, f.e, &n) != 1 || n < 0) {
            return 0;
        }
        out[0] = n;
        out[1] = out[2] = 1;
        return 1;
    }
    if (k != MOY_JSON_ARR) {
        return 0;
    }
    moy_json_iter_t it;
    const char *v, *ve;
    int64_t x[3] = { 0, 1, 1 };
    int i = 0;
    moy_json_iter(&it, f.v, f.e);
    while (moy_json_next(&it, NULL, NULL, &v, &ve)) {
        if (i == 3) {
            return 0;
        }
        if (moy_json_int(v, ve, &x[i]) != 1) {
            return 0;
        }
        i++;
    }
    if (i == 0 || x[0] < 0 || x[1] < 1 || x[1] > 4 || x[2] < 1 || x[2] > 4) {
        return 0;
    }
    memcpy(out, x, sizeof x);
    return 1;
}

static const char *const input_kinds[MOY_CAT_INPUT_KINDS] = {
    "buttons", "touch", "keyboard",
};

// SPEC.md 7.3's optional buttons, from its index 6 on: the names "buttons" lists.
static const char *const opt_buttons[] = {
    "run", "x", "y", "l", "r", "select", "start",
};

// "buttons" as a mask at each name's SPEC.md 7.3 index; a name off the list
// is no button (moycore refuses the manifest, a console reads what it can).
static int norm_buttons(moy_cat_json_t b) {
    int mask = 0;
    if (b.v == NULL || *b.v != '[') {
        return 0;
    }
    moy_json_iter_t it;
    const char *x, *xe;
    moy_json_iter(&it, b.v, b.e);
    while (moy_json_next(&it, NULL, NULL, &x, &xe)) {
        for (int i = 0; i < (int)(sizeof opt_buttons / sizeof opt_buttons[0]); i++) {
            if (*x == '"' && moy_json_str_is(x, xe, opt_buttons[i], strlen(opt_buttons[i]))) {
                mask |= 1 << (6 + i);
            }
        }
    }
    return mask;
}

static const struct {
    const char *name;
    uint16_t w, h;
} canvases[] = { { "320x240", 320, 240 }, { "160x120", 160, 120 },
                 { "128x128", 128, 128 } };

static int canvas_of(uint16_t w, uint16_t h) {
    for (size_t i = 0; i < sizeof canvases / sizeof canvases[0]; i++) {
        if (canvases[i].w == w && canvases[i].h == h) {
            return 1;
        }
    }
    return 0;
}

static void norm_canvas(moy_cat_entry_t *e, moy_cat_json_t f) {
    e->canvas = 0;
    e->canvas_raw = f;
    if (f.v == NULL || *f.v == 'n') {
        return;
    }
    e->canvas = 2;
    if (*f.v == '"') {
        for (size_t i = 0; i < sizeof canvases / sizeof canvases[0]; i++) {
            if (moy_json_str_is(f.v, f.e, canvases[i].name, strlen(canvases[i].name))) {
                e->canvas = 1;
                e->canvas_w = canvases[i].w;
                e->canvas_h = canvases[i].h;
            }
        }
    } else if (*f.v == '{') {
        moy_cat_json_t w = field(f.v, f.e, "width"), h = field(f.v, f.e, "height");
        int64_t iw, ih;
        if (w.v != NULL && h.v != NULL && moy_json_int(w.v, w.e, &iw) == 1
            && moy_json_int(h.v, h.e, &ih) == 1 && iw >= 0 && ih >= 0
            && iw < 65536 && ih < 65536 && canvas_of((uint16_t)iw, (uint16_t)ih)) {
            e->canvas = 1;
            e->canvas_w = (uint16_t)iw;
            e->canvas_h = (uint16_t)ih;
        }
    }
}

// -- the scene names and the icon rows ---------------------------------------------------

typedef struct {
    arena_t *a;
    const char **name;
    size_t *n;
    size_t len, cap;
} names_t;

static int names_add(names_t *s, const char *p, size_t n) {
    if (s->len == s->cap) {
        size_t cap = s->cap ? s->cap * 2u : 8u;
        const char **nm = aalloc(s->a, cap * sizeof(char *));
        size_t *nn = aalloc(s->a, cap * sizeof(size_t));
        if (nm == NULL || nn == NULL) {
            return MOY_ENOMEM;
        }
        if (s->len) {
            memcpy(nm, s->name, s->len * sizeof(char *));
            memcpy(nn, s->n, s->len * sizeof(size_t));
        }
        s->name = nm;
        s->n = nn;
        s->cap = cap;
    }
    s->name[s->len] = p;
    s->n[s->len++] = n;
    return 0;
}

static int scene_ent(void *ctx, const char *name, size_t n, int is_dir,
                     uint32_t size) {
    (void)is_dir;
    (void)size;
    names_t *s = ctx;
    size_t xn = sizeof(SCENE_EXT) - 1u;
    if (n < xn || memcmp(name + n - xn, SCENE_EXT, xn) != 0) {
        return 0;
    }
    char *d = adup(s->a, name, n - xn);
    return d == NULL ? MOY_ENOMEM : names_add(s, d, n - xn);
}

static int bytes_cmp(const char *a, size_t an, const char *b, size_t bn) {
    int c = memcmp(a, b, an < bn ? an : bn);
    return c ? c : (an < bn ? -1 : an > bn);
}

static void sort_names(const char **nm, size_t *nn, size_t len) {
    for (size_t i = 1; i < len; i++) {
        const char *p = nm[i];
        size_t n = nn[i], j = i;
        while (j > 0 && bytes_cmp(nm[j - 1u], nn[j - 1u], p, n) > 0) {
            nm[j] = nm[j - 1u];
            nn[j] = nn[j - 1u];
            j--;
        }
        nm[j] = p;
        nn[j] = n;
    }
}

// The scene names, the manifest's order then the scenes/ listing's: 0,
// MOY_ENOMEM, or 1 when the manifest's order holds a value a dict key cannot
// be (the cart is dropped).
static int scene_names(rd_t *r, const char *man, const char *mend,
                       moy_cat_entry_t *e, const names_t *given) {
    names_t blobs = { &r->a, NULL, NULL, 0, 0 };
    const ent_t *sd = r->lst != NULL ? lst_exact(r->lst, SCENES, sizeof SCENES - 1u)
                                     : NULL;
    if (given != NULL) {
        blobs = *given;
    } else if (!(r->lst != NULL && ((sd != NULL && !sd->dir) || absent(r->lst, SCENES)))) {
        moy_vol_t v;
        const char *rest;
        if (at(r, SCENES, &v, &rest) == 0) {
            int rc = moy_vol_list(&v, rest, scene_ent, &blobs);
            if (rc == MOY_ENOMEM) {
                return rc;
            }
            if (rc != 0) {
                blobs.len = 0;
            }
        }
    }
    sort_names(blobs.name, blobs.n, blobs.len);
    uint8_t *taken = aalloc(&r->a, blobs.len + 1u);
    names_t out = { &r->a, NULL, NULL, 0, 0 };
    if (taken == NULL) {
        return MOY_ENOMEM;
    }
    moy_cat_json_t assets = vfield(man, mend, "assets");
    if (assets.v != NULL && *assets.v == '{') {
        moy_cat_json_t listed = field(assets.v, assets.e, "scenes");
        if (listed.v != NULL && *listed.v == '[') {
            moy_json_iter_t it;
            const char *v, *ve;
            moy_json_iter(&it, listed.v, listed.e);
            while (moy_json_next(&it, NULL, NULL, &v, &ve)) {
                if (*v == '[' || *v == '{') {
                    return 1;
                }
                if (*v != '"') {
                    continue;
                }
                for (size_t i = 0; i < blobs.len; i++) {
                    if (!taken[i] && moy_json_str_is(v, ve, blobs.name[i], blobs.n[i])) {
                        taken[i] = 1;
                        if (names_add(&out, blobs.name[i], blobs.n[i]) != 0) {
                            return MOY_ENOMEM;
                        }
                        break;
                    }
                }
            }
        }
    }
    for (size_t i = 0; i < blobs.len; i++) {
        if (!taken[i] && names_add(&out, blobs.name[i], blobs.n[i]) != 0) {
            return MOY_ENOMEM;
        }
    }
    e->scenes_n = out.len;
    e->scenes = out.name;
    e->scene_n = out.n;
    return 0;
}

static int py_space(unsigned char c) {
    return c == ' ' || (c >= 0x09 && c <= 0x0d) || (c >= 0x1c && c <= 0x1f);
}

static int ink(unsigned char c) {
    return (c >= '1' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
}

typedef struct {
    int64_t n, tw, th;
    int ox, oy, pw, ph, w, h;
    int y, inked, done;
    const char **want;
    size_t *want_n;
} rows_t;

// One line of the sheet (stripped here); 1 when the icon is in hand.
static int sheet_line(arena_t *a, rows_t *s, const char *p, size_t n) {
    while (n && py_space((unsigned char)*p)) {
        p++;
        n--;
    }
    while (n && py_space((unsigned char)p[n - 1u])) {
        n--;
    }
    if (n == 0) {
        return 0;
    }
    if (s->y >= s->h) {
        return 1;
    }
    if (!s->inked) {
        size_t lim = n < (size_t)s->w ? n : (size_t)s->w;
        for (size_t i = 0; i < lim; i++) {
            if (ink((unsigned char)p[i])) {
                s->inked = 1;
                break;
            }
        }
    }
    if (s->y >= s->oy && s->y < s->oy + s->ph) {
        size_t from = (size_t)s->ox < n ? (size_t)s->ox : n;
        size_t to = (size_t)(s->ox + s->pw) < n ? (size_t)(s->ox + s->pw) : n;
        char *d = adup(a, p + from, to - from);
        if (d == NULL) {
            return -1;
        }
        s->want[s->y - s->oy] = d;
        s->want_n[s->y - s->oy] = to - from;
    }
    s->y++;
    return s->inked && s->y >= s->oy + s->ph;
}

// `_sheet_icon`: the icon's rows off the top of the sheet.
static int sheet_icon(rd_t *r, moy_cat_entry_t *e) {
    e->rows = 0;
    if (absent(r->lst, SHEET)) {
        return 0;
    }
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f;
    if (at(r, SHEET, &v, &rest) != 0 || moy_vol_open(&v, rest, MOY_VOL_READ, &f) != 0) {
        return 0;
    }
    rows_t s;
    memset(&s, 0, sizeof s);
    s.w = 16 * 8;
    s.h = 32 * 8;
    int64_t n = 0, tw = 1, th = 1;
    if (e->icon_ok) {
        n = e->icon[0];
        tw = e->icon[1];
        th = e->icon[2];
    }
    if (n < 0 || n >= 16 * 32) {
        n = 0;
        tw = th = 1;
    }
    s.ox = (int)(n % 16) * 8;
    s.oy = (int)(n / 16) * 8;
    if (tw > (s.w - s.ox) / 8) {
        tw = (s.w - s.ox) / 8;
    }
    if (th > (s.h - s.oy) / 8) {
        th = (s.h - s.oy) / 8;
    }
    s.pw = (int)tw * 8;
    s.ph = (int)th * 8;
    s.want = aalloc(&r->a, (size_t)s.ph * sizeof(char *));
    s.want_n = aalloc(&r->a, (size_t)s.ph * sizeof(size_t));
    char *buf = aalloc(&r->a, 1024u);
    size_t lcap = 256u, ln = 0;
    char *line = moy_store_alloc(lcap);
    int bad = s.want == NULL || s.want_n == NULL || buf == NULL || line == NULL;
    int stop = 0;
    while (!bad && !stop) {
        size_t got = 0;
        if (moy_vol_read(f, buf, 1024u, &got) != 0) {
            bad = 1;
            break;
        }
        if (got == 0) {
            break;
        }
        for (size_t i = 0; i < got && !stop; i++) {
            if (buf[i] == '\n') {
                int k = sheet_line(&r->a, &s, line, ln);
                ln = 0;
                if (k < 0) {
                    bad = 1;
                }
                stop = k != 0;
                continue;
            }
            if (ln == lcap) {
                char *nl = moy_store_alloc(lcap * 2u);
                if (nl == NULL) {
                    bad = 1;
                    break;
                }
                memcpy(nl, line, ln);
                moy_store_free(line, lcap);
                line = nl;
                lcap *= 2u;
            }
            line[ln++] = buf[i];
        }
    }
    if (!bad && !stop && ln) {
        if (sheet_line(&r->a, &s, line, ln) < 0) {
            bad = 1;
        }
    }
    if (line != NULL) {
        moy_store_free(line, lcap);
    }
    moy_vol_close(f);
    if (bad || !s.inked) {
        return 0;
    }
    e->rows = 1;
    e->pw = (uint16_t)s.pw;
    e->ph = (uint16_t)s.ph;
    e->want = s.want;
    e->want_n = s.want_n;
    return 0;
}

// -- one cart -------------------------------------------------------------------------

static const char *const known[] = { "sprites.moygfx", "map.moymap",
                                     "flags.moyflags", "config.json" };

// The payloads of a whole load: 1 and the cart, or 0 for no cart.
static int load_payloads(rd_t *r, moy_cart_t *c, const char *man,
                         const char *mend, moy_cat_note_fn note, void *ctx);

// One folder read: 1 and the entry -- the cart whole into `c`
// when it is not NULL -- or 0 for no cart.
static int read_entry(rd_t *r, moy_cat_entry_t *e, moy_cart_t *c,
                      moy_cat_note_fn note, void *ctx) {
    memset(e, 0, sizeof *e);
    e->input_n = MOY_CAT_NO_INPUT;
    const char *slash = strrchr(r->path, '/');
    e->folder = slash != NULL ? slash + 1 : r->path;
    e->folder_n = strlen(e->folder);
    // The id is the manifest's (is_cart_id: no ':') or the folder's name, so
    // a folder named with a ':' is no cart: ids holding one are scripts'
    // (runtime/shell/console.py's SCRIPT_ID), and a cart never shares one.
    if (memchr(e->folder, ':', e->folder_n) != NULL) {
        if (note != NULL) {
            note(ctx, "folder name", r->path, "a cart's folder name holds no ':'");
        }
        return 0;
    }

    char *mpath = ajoin(&r->a, r->path, MANIFEST);
    if (mpath == NULL) {
        return 0;
    }
    moy_buf_t b = { NULL, 0 };
    int rc = moy_fs_read_in(mpath, r->here, r->here != NULL ? MANIFEST : NULL, &b);
    char *broken = NULL;
    if (rc != 0) {
        broken = aalloc(&r->a, 72u);
        if (broken != NULL) {
            const char *nm = errno_name(rc);
            if (nm != NULL) {
                snprintf(broken, 72u, "manifest.json: [Errno %d] %s", rc, nm);
            } else {
                snprintf(broken, 72u, "manifest.json: [Errno %d]", rc);
            }
        }
    } else {
        char *keep = adup(&r->a, b.p, b.n);
        size_t n = b.n;
        moy_buf_free(&b);
        if (keep == NULL) {
            return 0;
        }
        if (!moy_utf8_valid(keep, n)) {
            broken = "manifest.json: invalid UTF-8";
        } else if (moy_json_valid(keep, n) != MOY_JSON_OK) {
            broken = "manifest.json: syntax error in JSON";
        } else if (*moy_json_ws(keep, keep + n) != '{') {
            broken = "manifest.json: not an object";
        } else {
            const char *s = moy_json_ws(keep, keep + n);
            const char *end = moy_json_value(s, keep + n, 1u);
            e->man = s;
            e->man_n = (size_t)(end - s);
        }
    }
    if (broken != NULL && !has(r, MANIFEST)) {
        if (note != NULL) {
            note(ctx, "manifest bad", r->path, broken);
        }
        return 0;
    }
    if (broken != NULL) {
        if (note != NULL) {
            note(ctx, "manifest bad", r->path, broken);
        }
        e->broken = broken;
        const char *t;
        size_t tn = project_title(r->path, &t);
        size_t qn = moy_json_quote(t, tn, NULL, 0);
        char *m = aalloc(&r->a, qn + 16u);
        if (m == NULL) {
            return 0;
        }
        memcpy(m, "{\"title\": ", 10);
        moy_json_quote(t, tn, m + 10, qn);
        m[10 + qn] = '}';
        e->man = m;
        e->man_n = qn + 11u;
    }
    const char *man = e->man, *mend = e->man + e->man_n;

    e->format = field(man, mend, "format");
    moy_cat_json_t needs = field(man, mend, "needs");
    if (needs.v != NULL && *needs.v == '{') {
        e->needs = needs;
    }
    e->spec = is_moy_format(e->format);
    e->runtime = field(man, mend, "runtime");
    e->compiled = is_str(e->runtime, "wasm");
    // A native cart (docs/os_2026-11/tiers.md section 1) is compiled too, its
    // main its first chip's module, main.<chip>.elf (tools/elf_cart.py).
    moy_cat_json_t chips = vfield(man, mend, "native");
    moy_cat_json_t chip0 = { NULL, NULL };
    if (chips.v != NULL && *chips.v == '[') {
        e->native = chips;
        moy_json_iter_t it;
        moy_json_iter(&it, chips.v, chips.e);
        const char *k, *ke;
        if (moy_json_next(&it, &k, &ke, &chip0.v, &chip0.e) && *chip0.v == '"') {
            e->compiled = 1;
        } else {
            chip0.v = NULL;
        }
    }
    moy_cat_json_t mainf = field(man, mend, "main");
    const char *main;
    size_t main_n = 0;
    if (mainf.v != NULL) {
        main = str_of(&r->a, mainf, &main_n);
        if (main == NULL) {
            if (note != NULL) {
                note(ctx, "unreadable", r->path, "main is not a name");
            }
            return 0;
        }
    } else if (chip0.v != NULL) {
        size_t cn = 0;
        const char *chip = str_of(&r->a, chip0, &cn);
        char *m = chip == NULL ? NULL : aalloc(&r->a, cn + 10u);
        if (m == NULL) {
            return 0;
        }
        memcpy(m, "main.", 5u);
        memcpy(m + 5, chip, cn);
        memcpy(m + 5 + cn, ".elf", 5u);
        main = m;
        main_n = cn + 9u;
    } else {
        main = e->compiled ? "main.wasm" : e->spec ? "main.lua" : "main.py";
        main_n = strlen(main);
    }
    if (broken != NULL && !has(r, main)) {
        static const char *const alts[] = { "main.py", "main.lua" };
        for (int i = 0; i < 2; i++) {
            if (has(r, alts[i])) {
                main = alts[i];
                main_n = strlen(main);
                break;
            }
        }
    }
    // A compiled Python cart's main is its bytecode (runtime/carts/code_area.py):
    // a module, as a wasm cart's is, with its source to read under src/.
    if (main_n > 4u && memcmp(main + main_n - 4u, ".mpy", 4u) == 0) {
        e->compiled = 1;
    }
    // A Python main with its compiled copy beside it runs the copy while the
    // copy names main as it stands, and main's text is not read (copy_current).
    const char *copy = NULL;
    uint32_t copy_flags = 0;
    if (c != NULL && !e->compiled && main_n > 3u && memcmp(main + main_n - 3u, ".py", 3u) == 0
        && runtime_is(e, "python")) {
        char *m = aalloc(&r->a, main_n + 2u);
        if (m == NULL) {
            return 0;
        }
        memcpy(m, main, main_n - 3u);
        memcpy(m + main_n - 3u, ".mpy", 5u);
        if (copy_current(r, main, m, &copy_flags)) {
            copy = m;
        }
    }
    // A Lua main with its signed chunk beside it (`main.luac`, tools/lua_sign.py)
    // runs the chunk from the code area, and main's text is not read; nor is
    // the text of a source with its own chunk beside it (load_payloads).
    int lean_lua = 0;
    if (c != NULL && !e->compiled && main_n > 4u && memcmp(main + main_n - 4u, ".lua", 4u) == 0
        && runtime_is(e, "lua")) {
        lean_lua = r->lean;
        char *m = aalloc(&r->a, main_n + 2u);
        if (m == NULL) {
            return 0;
        }
        memcpy(m, main, main_n);
        memcpy(m + main_n, "c", 2u);
        if (has(r, m)) {
            copy = m;
        }
    }
    // A web cart's main is the browser console's pack (native/moy_net/moy_page.h):
    // bytes the webhost serves a piece at a time, never text a load reads.
    // A lean load leaves a Lua main's text in the folder, where its run reads
    // it as it parses (moycore_lua_exec_file).
    if (c != NULL && !e->compiled && copy == NULL && !lean_lua && !is_str(e->runtime, "web")) {
        moy_buf_t b = { NULL, 0 };
        char *full = ajoin(&r->a, r->path, main);
        int src_rc = full == NULL ? MOY_ENOMEM
                     : moy_fs_read_in(full, r->here, r->here != NULL ? main : NULL, &b);
        if (src_rc == 0) {
            c->src = adup(&r->a, b.p, b.n);
            c->src_n = b.n;
            moy_buf_free(&b);
            if (c->src == NULL) {
                return 0;
            }
            if (!moy_utf8_valid(c->src, c->src_n)) {
                if (note != NULL) {
                    note(ctx, "unreadable", r->path, "main is not UTF-8");
                }
                return 0;
            }
        } else if (broken == NULL) {
            if (note != NULL) {
                note(ctx, "main missing", r->path, NULL);
            }
            return 0;
        } else {
            c->src = "";
        }
    } else if (broken == NULL && !has(r, main)) {
        if (note != NULL) {
            note(ctx, "main missing", r->path, NULL);
        }
        return 0;
    } else if (copy != NULL) {
        c->src = NULL;
        c->mpy = copy;
        c->mpy_n = strlen(copy);
        c->mpy_flags = copy_flags;
    } else if (lean_lua) {
        c->src = NULL;
    } else if (c != NULL) {
        c->src = "";                    // a module or a pack has no text
    }
    e->main = main;
    e->main_n = main_n;

    e->title = field(man, mend, "title");
    e->author = field(man, mend, "author");
    e->type = vkind(man, mend, "type", '"');
    e->fps = field(man, mend, "fps");
    e->palette = field(man, mend, "palette");
    e->extensions = field(man, mend, "extensions");
    e->edit = vfield(man, mend, "edit");
    e->permissions = vkind(man, mend, "permissions", '[');
    e->required = vkind(man, mend, "required", '[');
    e->handles = vfield(man, mend, "handles");
    e->receives = vkind(man, mend, "receives", '[');
    e->entries = vfield(man, mend, "entries");
    e->achievements = vfield(man, mend, "achievements");
    e->pictures = vfield(man, mend, "pictures");
    e->screen = vfield(man, mend, "min_screen");
    e->saver = vfield(man, mend, "saver");
    moy_cat_json_t v = field(man, mend, "version");
    if (v.v != NULL) {
        e->version.kind = moy_json_int(v.v, v.e, &e->version.value);
        e->version.json = v;
    }
    if (e->compiled) {
        moy_cat_json_t m = field(man, mend, "memory");
        if (m.v != NULL) {
            e->memory.kind = moy_json_int(m.v, m.e, &e->memory.value);
            e->memory.json = m;
        }
    }
    // Every cart's (moy-spec SPEC.md 9.1): a Lua or Python cart keeps files
    // as a compiled one does.
    e->writable = field(man, mend, "writable");
    if (e->writable.v != NULL && *e->writable.v == '[') {
        moy_json_iter_t it;
        const char *x, *xe;
        e->writable_ok = 1;
        moy_json_iter(&it, e->writable.v, e->writable.e);
        while (moy_json_next(&it, NULL, NULL, &x, &xe)) {
            if (*x != '"') {
                e->writable_ok = 0;
            }
        }
    }
    moy_cat_json_t ar = vfield(man, mend, "audio_ring");
    if (ar.v != NULL) {
        e->audio_ring.kind = moy_json_int(ar.v, ar.e, &e->audio_ring.value);
        e->audio_ring.json = ar;
    }
    moy_cat_json_t api = vfield(man, mend, "api");
    if (api.v != NULL) {
        e->api.kind = moy_json_int(api.v, api.e, &e->api.value);
        e->api.json = api;
    }
    moy_cat_json_t g = vfield(man, mend, "graduated");
    e->graduated = g.v != NULL && moy_json_truthy(g.v, g.e);
    moy_cat_json_t gl = vfield(man, mend, "glass");
    e->glass = gl.v != NULL && gl.e - gl.v == 4 && memcmp(gl.v, "true", 4) == 0;
    moy_cat_json_t an = vfield(man, mend, "animates");
    e->animates = an.v != NULL && an.e - an.v == 4 && memcmp(an.v, "true", 4) == 0;
    moy_cat_json_t fr = vfield(man, mend, "start_page");
    e->front = fr.v != NULL && fr.e - fr.v == 4 && memcmp(fr.v, "true", 4) == 0;
    moy_cat_json_t wa = vfield(man, mend, "wasi");
    e->wasi = wa.v != NULL && wa.e - wa.v == 4 && memcmp(wa.v, "true", 4) == 0;
    moy_cat_json_t ro = vfield(man, mend, "read_only");
    e->read_only = ro.v != NULL && ro.e - ro.v == 4 && memcmp(ro.v, "true", 4) == 0;
    e->icon_ok = norm_icon(field(man, mend, "icon"), e->icon);
    moy_cat_json_t in = field(man, mend, "input");
    if (in.v != NULL && *in.v == '[') {
        moy_json_iter_t it;
        const char *x, *xe;
        size_t cnt = 0;
        moy_json_iter(&it, in.v, in.e);
        while (moy_json_next(&it, NULL, NULL, &x, &xe)) {
            cnt++;
        }
        uint8_t *kinds = aalloc(&r->a, cnt + 1u);
        if (kinds == NULL) {
            return 0;
        }
        size_t k = 0;
        moy_json_iter(&it, in.v, in.e);
        while (moy_json_next(&it, NULL, NULL, &x, &xe)) {
            for (int i = 0; i < MOY_CAT_INPUT_KINDS; i++) {
                if (*x == '"' && moy_json_str_is(x, xe, input_kinds[i],
                                                 strlen(input_kinds[i]))) {
                    kinds[k++] = (uint8_t)i;
                }
            }
        }
        if (k) {
            e->input_n = k;
            e->input = kinds;
        }
    }
    e->buttons = norm_buttons(field(man, mend, "buttons"));
    norm_canvas(e, field(man, mend, "canvas"));
    norm_desc(&r->a, field(man, mend, "description"), e);
    norm_genre(field(man, mend, "genre"), e);
    norm_tags(field(man, mend, "tags"), e);

    moy_cat_json_t id = field(man, mend, "id");
    size_t idn = 0;
    char *ids = broken == NULL ? str_of(&r->a, id, &idn) : NULL;
    if (ids != NULL && is_cart_id(ids, idn) && id_may_name(r, ids, idn, e->folder, e->folder_n)) {
        e->id = ids;
        e->id_n = idn;
    } else {
        e->id = e->folder;
        e->id_n = e->folder_n;
        if (e->id_n >= 4u && memcmp(e->id + e->id_n - 4u, MOY_CAT_EXT, 4u) == 0) {
            e->id_n -= 4u;
        }
    }

    if (r->lst != NULL) {
        if (lst_exact(r->lst, main, main_n) != NULL) {
            e->has |= MOY_CAT_HAS_MAIN;
        }
        for (size_t i = 0; i < 4; i++) {
            if (lst_exact(r->lst, known[i], strlen(known[i])) != NULL) {
                e->has |= (i == 0 ? MOY_CAT_HAS_SPRITES : i == 1 ? MOY_CAT_HAS_MAP
                           : i == 2 ? MOY_CAT_HAS_FLAGS : MOY_CAT_HAS_CONFIG);
            }
        }
        const ent_t *x = lst_exact(r->lst, SCENES, sizeof SCENES - 1u);
        if (x != NULL && x->dir) {
            e->has |= MOY_CAT_HAS_SCENES;
        }
        x = lst_exact(r->lst, "cover.png", 9u);
        if (x != NULL && !x->dir) {
            e->has |= MOY_CAT_HAS_COVER;
            e->cover_size = x->size;
        }
        x = lst_exact(r->lst, "journal", 7u);
        if (x != NULL && x->dir) {
            e->has |= MOY_CAT_HAS_JOURNAL;
        }
    }
    if (e->graduated) {
        e->has |= MOY_CAT_GRADUATED;
    }
    if (broken != NULL) {
        e->has |= MOY_CAT_BROKEN;
    }
    if (e->compiled) {
        e->has |= MOY_CAT_COMPILED;
    }

    if (c != NULL) {
        return load_payloads(r, c, man, mend, note, ctx) && !r->a.failed;
    }
    rc = scene_names(r, man, mend, e, NULL);
    if (rc != 0) {
        if (note != NULL && rc == 1) {
            note(ctx, "unreadable", r->path, "unhashable scene name");
        }
        return 0;
    }
    sheet_icon(r, e);
    return !r->a.failed;
}

// -- the rest of a cart, whole ----------------------------------------------------------

// A file of the folder read whole into the arena: 0, or the read's errno.
static int slurp(rd_t *r, const char *name, const char **out, size_t *n) {
    moy_vol_t v;
    const char *rest;
    moy_buf_t b = { NULL, 0 };
    int rc = at(r, name, &v, &rest);
    if (rc == 0) {
        rc = moy_fs_read_vol(&v, rest, (size_t)-1, &b);
    }
    if (rc != 0) {
        return rc;
    }
    *out = adup(&r->a, b.p, b.n);
    *n = b.n;
    moy_buf_free(&b);
    return *out == NULL ? MOY_ENOMEM : 0;
}

// What a text payload read with `except OSError` makes of the file: 1 and the
// text, 0 for absent (None), -1 for text that is not UTF-8 (the cart fails).
static int text(rd_t *r, const char *name, const char **out, size_t *n) {
    *out = NULL;
    *n = 0;
    if (slurp(r, name, out, n) != 0) {
        *out = NULL;
        return 0;
    }
    return moy_utf8_valid(*out, *n) ? 1 : -1;
}

// What `json.loads(_read(...))` under `except (OSError, ValueError)` makes of
// the file: its value's span, or none.
static moy_load_json_t json_file(rd_t *r, const char *name) {
    moy_load_json_t j = { NULL, NULL };
    const char *t;
    size_t n;
    if (slurp(r, name, &t, &n) == 0 && moy_utf8_valid(t, n)) {
        const char *s = moy_json_ws(t, t + n);
        const char *e = moy_json_value(s, t + n, 1u);
        if (e != NULL && moy_json_ws(e, t + n) == t + n) {
            j.p = s;
            j.e = e;
        }
    }
    return j;
}

// Whether dict(x) -- or a dict's update(x) -- takes the value: a mapping, or
// pairs (each a two-element list whose first is hashable), or "".
static int dict_takes(const char *v, const char *ve) {
    if (*v == '{') {
        return 1;
    }
    if (*v == '"') {
        return ve - v == 2;
    }
    if (*v != '[') {
        return 0;
    }
    moy_json_iter_t it, pair;
    const char *x, *xe, *k, *ke, *y, *ye, *z, *ze;
    moy_json_iter(&it, v, ve);
    while (moy_json_next(&it, NULL, NULL, &x, &xe)) {
        if (*x != '[') {
            return 0;
        }
        moy_json_iter(&pair, x, xe);
        if (!moy_json_next(&pair, NULL, NULL, &k, &ke)
            || !moy_json_next(&pair, NULL, NULL, &y, &ye)
            || moy_json_next(&pair, NULL, NULL, &z, &ze)
            || *k == '[' || *k == '{') {
            return 0;
        }
    }
    return 1;
}

typedef struct {
    rd_t *r;
    moy_load_file_t *f;
    size_t len, cap;
    const char *sub, *ext;
    int bad;                    // a file that is not UTF-8
    int skip_bad;               // ...is skipped rather than failing the cart
    int lazy;                   // each file's name, its text left for its reader
} files_t;

static int files_add(files_t *l, const char *name, size_t nn, const char *t,
                     size_t n) {
    if (l->len == l->cap) {
        size_t cap = l->cap ? l->cap * 2u : 8u;
        moy_load_file_t *f = aalloc(&l->r->a, cap * sizeof(moy_load_file_t));
        if (f == NULL) {
            return MOY_ENOMEM;
        }
        if (l->len) {
            memcpy(f, l->f, l->len * sizeof(moy_load_file_t));
        }
        l->f = f;
        l->cap = cap;
    }
    char *nm = adup(&l->r->a, name, nn);
    if (nm == NULL) {
        return MOY_ENOMEM;
    }
    l->f[l->len++] = (moy_load_file_t){ nm, nn, t, n };
    return 0;
}

// One entry of an assets folder (images/, scenes/, src/): read, kept under
// its name less the extension.
static int asset_ent(void *ctx, const char *name, size_t n, int is_dir,
                     uint32_t size) {
    (void)is_dir;
    (void)size;
    files_t *l = ctx;
    size_t xn = strlen(l->ext);
    if (n < xn || memcmp(name + n - xn, l->ext, xn) != 0) {
        return 0;
    }
    return files_add(l, name, n, NULL, 0);
}

static int read_assets(files_t *l) {
    moy_vol_t v;
    const char *rest;
    if (at(l->r, l->sub, &v, &rest) != 0) {
        return 0;
    }
    char *dir = adup(&l->r->a, rest, strlen(rest));
    if (dir == NULL) {
        return MOY_ENOMEM;
    }
    int rc = moy_vol_list(&v, dir, asset_ent, l);
    if (rc == MOY_ENOMEM) {
        return rc;
    }
    if (rc != 0) {
        l->len = 0;
        return 0;
    }
    size_t keep = 0;
    for (size_t i = 0; i < l->len; i++) {
        size_t pn = strlen(l->sub) + l->f[i].name_n + 2u;
        char *p = aalloc(&l->r->a, pn);
        if (p == NULL) {
            return MOY_ENOMEM;
        }
        snprintf(p, pn, "%s/%s", l->sub, l->f[i].name);
        const char *t;
        size_t tn;
        int k = text(l->r, p, &t, &tn);
        if (k == 0) {
            continue;                   // an unreadable entry: fewer assets
        }
        if (k < 0) {
            if (l->skip_bad) {
                continue;
            }
            l->bad = 1;
            return 0;
        }
        moy_load_file_t f = l->f[i];
        f.text = l->lazy ? NULL : t;
        f.n = l->lazy ? 0 : tn;
        size_t xn = strlen(l->ext);
        f.name_n -= xn;
        ((char *)f.name)[f.name_n] = 0;
        l->f[keep++] = f;
    }
    l->len = keep;
    return 0;
}

static int by_name(const void *a, const void *b) {
    const moy_load_file_t *x = a, *y = b;
    return bytes_cmp(x->name, x->name_n, y->name, y->name_n);
}

// Whether Lua script `nm` has its signed chunk (`nm` + "c") beside it.
static int lua_chunk_beside(rd_t *r, const char *nm, size_t nn) {
    char buf[128];
    if (nn < 4u || nn + 2u > sizeof buf || memcmp(nm + nn - 4u, ".lua", 4u) != 0) {
        return 0;
    }
    memcpy(buf, nm, nn);
    memcpy(buf + nn, "c", 2u);
    return has(r, buf);
}

// The folder's images.moypak, its directory read into `packed` (moy_load.h):
// a pack laid out as runtime/carts/moyimg.py's pack_images writes it. No
// pack, a foreign one or a torn directory is fewer images, never a failed
// load; only the arena running out fails it.
#define PACK "images.moypak"
#define PACK_MAGIC "moypak1\n"
#define PACK_HEAD 16u

static int read_pack(rd_t *r, const files_t *loose, moy_cart_t *c) {
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f;
    if (!has(r, PACK) || at(r, PACK, &v, &rest) != 0
        || moy_vol_open(&v, rest, MOY_VOL_READ, &f) != 0) {
        return 0;
    }
    uint8_t head[PACK_HEAD];
    uint8_t *d = NULL;
    size_t got = 0, have = 0;
    uint32_t size = 0, count = 0;
    int ok = moy_vol_size(f, &size) == 0
             && moy_vol_read(f, head, PACK_HEAD, &got) == 0 && got == PACK_HEAD
             && memcmp(head, PACK_MAGIC, 8u) == 0;
    if (ok) {
        count = le32(head + 8);
        uint32_t dir_n = le32(head + 12);
        if (dir_n > size - PACK_HEAD) {
            dir_n = size - PACK_HEAD;   // a torn directory: the entries it holds
        }
        d = aalloc(&r->a, dir_n + 1u);
        if (d == NULL) {
            moy_vol_close(f);
            return MOY_ENOMEM;
        }
        ok = moy_vol_read(f, d, dir_n, &have) == 0;
    }
    moy_vol_close(f);
    if (!ok) {
        return 0;
    }
    size_t most = have / 9u < count ? have / 9u : count;
    moy_load_ref_t *refs = aalloc(&r->a, sizeof(moy_load_ref_t) * (most + 1u));
    if (refs == NULL) {
        return MOY_ENOMEM;
    }
    size_t p = 0, n = 0;
    for (uint32_t i = 0; i < count && n < most; i++) {
        if (p >= have) {
            break;
        }
        size_t ln = d[p];
        if (p + 9u + ln > have || !moy_utf8_valid((const char *)d + p + 1, ln)) {
            break;
        }
        const char *nm = (const char *)d + p + 1;
        uint32_t at_ = le32(d + p + 1 + ln), len = le32(d + p + 5 + ln);
        p += 9u + ln;
        if ((uint64_t)at_ + len > size) {
            continue;
        }
        int named = 0;
        for (size_t k = 0; k < loose->len && !named; k++) {
            named = loose->f[k].name_n == ln && memcmp(loose->f[k].name, nm, ln) == 0;
        }
        if (named) {
            continue;
        }
        char *s = aalloc(&r->a, ln + 1u);
        if (s == NULL) {
            return MOY_ENOMEM;
        }
        memcpy(s, nm, ln);
        s[ln] = 0;
        refs[n++] = (moy_load_ref_t){ s, ln, at_, len };
    }
    c->packed = refs;
    c->packed_n = n;
    return 0;
}

static int load_payloads(rd_t *r, moy_cart_t *c, const char *man,
                         const char *mend, moy_cat_note_fn note, void *ctx) {
    moy_cat_entry_t *e = &c->e;
    files_t before = { r, NULL, 0, 0, NULL, NULL, 0, 0, 0 };
    files_t after = { r, NULL, 0, 0, NULL, NULL, 0, 0, 0 };
    const char *why = NULL;
    if (e->compiled) {
        // A compiled cart's src/ is its Code tab's, never its run's: the
        // names, each text read when the tab asks (moy_carts.source_text).
        files_t src = { r, NULL, 0, 0, "src", "", 0, 1, 1 };
        if (read_assets(&src) != 0) {
            return 0;
        }
        if (src.len > 1) {
            qsort(src.f, src.len, sizeof(moy_load_file_t), by_name);
        }
        for (size_t i = 0; i < src.len; i++) {      // named "src/<file>"
            size_t nn = src.f[i].name_n + 4u;
            char *nm = aalloc(&r->a, nn + 1u);
            if (nm == NULL) {
                return 0;
            }
            snprintf(nm, nn + 1u, "src/%s", src.f[i].name);
            src.f[i].name = nm;
            src.f[i].name_n = nn;
        }
        after = src;
    } else {
        moy_cat_json_t names = field(man, mend, "sources");
        if (names.v != NULL && moy_json_truthy(names.v, names.e)) {
            if (*names.v != '[') {
                why = "sources is not a list";
            } else {
                moy_json_iter_t it;
                const char *x, *xe;
                int has_main = 0, seen_main = 0;
                moy_json_iter(&it, names.v, names.e);
                while (moy_json_next(&it, NULL, NULL, &x, &xe)) {
                    if (*x == '"' && moy_json_str_is(x, xe, e->main, e->main_n)) {
                        has_main = 1;
                    }
                }
                if (!has_main) {
                    why = "sources without main";
                }
                moy_json_iter(&it, names.v, names.e);
                while (why == NULL && moy_json_next(&it, NULL, NULL, &x, &xe)) {
                    if (*x != '"') {
                        why = "a source that is not a name";
                        break;
                    }
                    size_t nn = moy_json_strlen(x, xe);
                    char *nm = aalloc(&r->a, nn + 1u);
                    if (nm == NULL) {
                        return 0;
                    }
                    moy_json_str(x, xe, nm);
                    nm[nn] = 0;
                    if (nn == e->main_n && memcmp(nm, e->main, nn) == 0) {
                        seen_main = 1;
                        continue;
                    }
                    const char *t = NULL;
                    size_t tn = 0;
                    int k = c->mpy != NULL && lua_chunk_beside(r, nm, nn) ? 1
                            : r->lean && runtime_is(e, "lua") && nn > 4u
                              && memcmp(nm + nn - 4u, ".lua", 4u) == 0 ? has(r, nm)
                            : text(r, nm, &t, &tn);
                    if (k < 0) {
                        why = "a source that is not UTF-8";
                        break;
                    }
                    if (k == 0) {
                        if (e->broken == NULL) {
                            why = "source missing";
                            break;
                        }
                        continue;
                    }
                    if (files_add(seen_main ? &after : &before, nm, nn, t, tn) != 0) {
                        return 0;
                    }
                }
            }
        }
    }
    if (why != NULL) {
        if (note != NULL) {
            note(ctx, "unreadable", r->path, why);
        }
        return 0;
    }
    c->before = before.f;
    c->before_n = before.len;
    c->after = after.f;
    c->after_n = after.len;

    moy_cat_json_t cfg = vfield(man, mend, "config");
    if (cfg.v != NULL && !dict_takes(cfg.v, cfg.e)) {
        why = "config is not a mapping";
    }
    c->cfg_manifest.p = cfg.v;
    c->cfg_manifest.e = cfg.e;
    moy_load_json_t file = json_file(r, "config.json");
    if (why == NULL && file.p != NULL && !dict_takes(file.p, file.e)) {
        why = "config.json is not a mapping";
    }
    c->cfg_file = file;
    int k;
    if (why == NULL && !r->lean && (k = text(r, "flags.moyflags", &c->flags, &c->flags_n)) < 0) {
        why = "flags are not UTF-8";
    }
    if (why == NULL && !r->lean && (k = text(r, SHEET, &c->sprites, &c->sprites_n)) < 0) {
        why = "sprites are not UTF-8";
    }
    if (why == NULL && !r->lean && (k = text(r, "map.moymap", &c->map, &c->map_n)) < 0) {
        why = "map is not UTF-8";
    }
    if (!r->lean) {
        c->sounds = json_file(r, "sounds.json");
    }
    c->blocks = json_file(r, "blocks.json");
    if (c->blocks.p != NULL && *c->blocks.p != '{') {   // no program: as one that does not read
        c->blocks.p = c->blocks.e = NULL;
    }
    files_t images = { r, NULL, 0, 0, "images", ".moyimg", 0, 0, 0 };
    files_t scenes = { r, NULL, 0, 0, SCENES, SCENE_EXT, 0, 0, r->lean };
    if (why == NULL && (read_assets(&images) != 0 || read_assets(&scenes) != 0)) {
        return 0;
    }
    if (why == NULL && (images.bad || scenes.bad)) {
        why = "an asset is not UTF-8";
    }
    if (why == NULL && read_pack(r, &images, c) != 0) {
        return 0;
    }
    if (why != NULL) {
        if (note != NULL) {
            note(ctx, "unreadable", r->path, why);
        }
        return 0;
    }
    if (scenes.len > 1) {
        qsort(scenes.f, scenes.len, sizeof(moy_load_file_t), by_name);
    }
    c->images = images.f;
    c->images_n = images.len;
    c->scenes = scenes.f;
    c->scenes_n = scenes.len;
    names_t blobs = { &r->a, NULL, NULL, 0, 0 };
    for (size_t i = 0; i < scenes.len; i++) {
        if (names_add(&blobs, scenes.f[i].name, scenes.f[i].name_n) != 0) {
            return 0;
        }
    }
    int rc = scene_names(r, man, mend, e, &blobs);
    if (rc != 0) {
        if (note != NULL && rc == 1) {
            note(ctx, "unreadable", r->path, "unhashable scene name");
        }
        return 0;
    }
    return 1;
}

// One folder, entered: its listing taken, its entry read and handed on.
static int one(const char *path, const moy_vol_t *v, const char *vpath,
               const names_t *sibs, moy_cat_fn fn, moy_cat_note_fn note, void *ctx) {
    rd_t r;
    memset(&r, 0, sizeof r);
    r.path = path;
    if (sibs != NULL) {
        r.sib = sibs->name;
        r.sib_n = sibs->n;
        r.sibs = sibs->len;
    }
    moy_vol_here_t h;
    lst_t lst = { &r.a, NULL, 0, 0 };
    int entered = v != NULL && moy_vol_enter(v, vpath, &h) == 0;
    if (entered) {
        r.here = &h;
        const char *dot = moy_vol_here_name(&h, "");
        if (dot != NULL && moy_vol_list(&h.v, dot, lst_add, &lst) == 0) {
            r.lst = &lst;
        }
    }
    moy_cat_entry_t e;
    int ok = read_entry(&r, &e, NULL, note, ctx);
    // Left before `fn`, which may raise past this frame: a here on a stack
    // the raise popped would stay on the list moy_vol_unwind walks.
    if (entered) {
        moy_vol_leave(&h);
    }
    int rc = ok ? fn(ctx, &e) : MOY_FS_NONE;
    afree(&r.a);
    return rc;
}

typedef struct {
    arena_t *a;
    const char **name;
    size_t *n;
    size_t len, cap;
} dirs_t;

static int root_ent(void *ctx, const char *name, size_t n, int is_dir,
                    uint32_t size) {
    (void)size;
    dirs_t *d = ctx;
    size_t xn = sizeof(MOY_CAT_EXT) - 1u;
    if (!is_dir || n < xn || memcmp(name + n - xn, MOY_CAT_EXT, xn) != 0) {
        return 0;
    }
    char *c = adup(d->a, name, n);
    return c == NULL ? MOY_ENOMEM : names_add((names_t *)d, c, n);
}

int moy_cat_scan(const char *root, moy_cat_fn fn, moy_cat_note_fn note,
                 void *ctx) {
    moy_vol_t v;
    const char *rest;
    arena_t a;
    memset(&a, 0, sizeof a);
    if (moy_vol_at(root, &v, &rest) != 0) {
        return MOY_FS_NONE;
    }
    dirs_t d = { &a, NULL, NULL, 0, 0 };
    int rc = moy_vol_list(&v, rest, root_ent, &d);
    if (rc != 0) {
        afree(&a);
        return rc == MOY_ENOMEM ? rc : MOY_FS_NONE;
    }
    sort_names(d.name, d.n, d.len);
    rc = 0;
    for (size_t i = 0; i < d.len && rc == 0; i++) {
        char *path = ajoin(&a, root, d.name[i]);
        char *vpath = ajoin(&a, rest, d.name[i]);
        if (path == NULL || vpath == NULL) {
            rc = MOY_ENOMEM;
            break;
        }
        if (i > 0) {
            moy_store_yield();
        }
        int r1 = one(path, &v, vpath, (const names_t *)&d, fn, note, ctx);
        if (r1 != 0 && r1 != MOY_FS_NONE) {
            rc = r1;
        }
    }
    afree(&a);
    return rc;
}

int moy_cat_entry(const char *path, moy_cat_fn fn, moy_cat_note_fn note,
                  void *ctx) {
    moy_vol_t v;
    const char *rest;
    if (moy_vol_at(path, &v, &rest) != 0) {
        rd_t r;
        memset(&r, 0, sizeof r);
        r.path = path;
        moy_cat_entry_t e;
        int ok = read_entry(&r, &e, NULL, note, ctx);
        int rc = ok ? fn(ctx, &e) : MOY_FS_NONE;
        afree(&r.a);
        return rc;
    }
    return one(path, &v, rest, NULL, fn, note, ctx);
}

int moy_cat_load(const char *path, int lean, moy_load_fn fn, moy_cat_note_fn note,
                 void *ctx) {
    rd_t r;
    memset(&r, 0, sizeof r);
    r.path = path;
    r.lean = lean;
    moy_vol_t v;
    const char *rest;
    moy_vol_here_t h;
    int entered = moy_vol_at(path, &v, &rest) == 0 && moy_vol_enter(&v, rest, &h) == 0;
    if (entered) {
        r.here = &h;
    }
    moy_cart_t c;
    memset(&c, 0, sizeof c);
    int ok = read_entry(&r, &c.e, &c, note, ctx);
    if (entered) {
        moy_vol_leave(&h);          // before `fn`, as `one` leaves it
    }
    int rc = ok ? fn(ctx, &c) : MOY_FS_NONE;
    afree(&r.a);
    return rc;
}

// -- whole folders ---------------------------------------------------------------------

static int collect(void *ctx, const char *name, size_t n, int is_dir,
                   uint32_t size) {
    (void)size;
    lst_t *l = ctx;
    return lst_add(l, name, n, is_dir, 0);
}

// A damaged card can hold a folder that has itself below it, so the walk stops
// TREE_DEPTH down and after TREE_FOLDERS folders, which no cart comes near.
#define TREE_DEPTH 16
#define TREE_FOLDERS 1024

static void rmtree(const char *path, int depth, int *folders) {
    arena_t a;
    memset(&a, 0, sizeof a);
    lst_t l = { &a, NULL, 0, 0 };
    moy_vol_t v;
    const char *rest;
    if (moy_vol_at(path, &v, &rest) != 0) {
        return;
    }
    if (moy_vol_list(&v, rest, collect, &l) == 0) {
        for (size_t i = 0; i < l.len; i++) {
            char *p = ajoin(&a, path, l.e[i].name);
            if (p == NULL) {
                break;
            }
            if (l.e[i].dir && depth < TREE_DEPTH && *folders > 0) {
                --*folders;
                rmtree(p, depth + 1, folders);
            } else {
                moy_fs_remove(p);
            }
        }
        moy_fs_remove(path);
    }
    afree(&a);
}

// moy_pmem.h's (weak: an image without the pmem record links none).
void moy_pmem_forget(const char *path);
#pragma weak moy_pmem_forget

void moy_cat_rmtree(const char *path) {
    if (moy_pmem_forget != NULL) {
        moy_pmem_forget(path);      // a cart's logged pmem goes with its folder
    }
    int folders = TREE_FOLDERS;
    rmtree(path, 0, &folders);
}

static int copy_file(const char *src, const char *dst) {
    moy_vol_t a, b;
    const char *ra, *rb;
    moy_vol_file_t *fi, *fo;
    if (moy_vol_at(src, &a, &ra) != 0 || moy_vol_open(&a, ra, MOY_VOL_READ, &fi) != 0) {
        return 0;
    }
    int rc = moy_vol_at(dst, &b, &rb);
    if (rc == 0) {
        rc = moy_vol_open(&b, rb, MOY_VOL_WRITE, &fo);
    }
    if (rc != 0) {
        moy_vol_close(fi);
        return rc == MOY_ENOSPC ? rc : 0;
    }
    char *buf = moy_store_alloc(4096u);
    rc = buf == NULL ? MOY_ENOMEM : 0;
    while (rc == 0) {
        size_t got = 0;
        if (moy_vol_read(fi, buf, 4096u, &got) != 0 || got == 0) {
            break;
        }
        rc = moy_vol_write(fo, buf, got);
    }
    moy_store_free(buf, 4096u);
    moy_vol_close(fi);
    int rc2 = moy_vol_close(fo);
    if (rc == 0) {
        rc = rc2;
    }
    return rc == MOY_ENOSPC ? rc : 0;
}

static int skip(const char *name, size_t n, const char *main) {
    static const char *const names[] = { "manifest.json", "config.json", "pmem.bin",
                                         "thumbs", "journal", "journal.jsonl",
                                         "cursor.json", "s" };
    for (size_t i = 0; i < sizeof names / sizeof names[0]; i++) {
        if (strcmp(name, names[i]) == 0) {
            return 1;
        }
    }
    return strcmp(name, main) == 0 || strncmp(name, "journal", 7) == 0
           || moy_fs_bak_name(name, n) || (n >= 4 && memcmp(name + n - 4, ".tmp", 4) == 0);
}

int moy_cat_copy(const char *src, const char *dst, const char *main) {
    arena_t a;
    memset(&a, 0, sizeof a);
    lst_t l = { &a, NULL, 0, 0 };
    moy_vol_t v;
    const char *rest;
    int rc = 0;
    if (moy_vol_at(src, &v, &rest) != 0 || moy_vol_list(&v, rest, collect, &l) != 0) {
        afree(&a);
        return 0;
    }
    for (size_t i = 0; i < l.len && rc == 0; i++) {
        if (skip(l.e[i].name, l.e[i].n, main)) {
            continue;
        }
        char *s = ajoin(&a, src, l.e[i].name), *d = ajoin(&a, dst, l.e[i].name);
        if (s == NULL || d == NULL) {
            rc = MOY_ENOMEM;
            break;
        }
        if (!l.e[i].dir) {
            rc = copy_file(s, d);
            continue;
        }
        lst_t kids = { &a, NULL, 0, 0 };
        moy_vol_t kv;
        const char *kr;
        if (moy_vol_at(s, &kv, &kr) != 0 || moy_vol_list(&kv, kr, collect, &kids) != 0) {
            continue;
        }
        moy_fs_mkdir(d);
        for (size_t k = 0; k < kids.len && rc == 0; k++) {
            char *ks = ajoin(&a, s, kids.e[k].name), *kd = ajoin(&a, d, kids.e[k].name);
            if (ks == NULL || kd == NULL) {
                rc = MOY_ENOMEM;
                break;
            }
            if (!kids.e[k].dir) {
                rc = copy_file(ks, kd);
            }
        }
    }
    afree(&a);
    return rc == MOY_ENOSPC ? rc : 0;
}

// -- a Lua cart's scripts in load order (moy_cat.h) ----------------------------

// A script name a state may load: a `.lua` file inside the folder.
static int lua_script_ok(const char *n, size_t nn) {
    if (nn < 5u || nn >= MOY_CAT_SCRIPT_MAX || memcmp(n + nn - 4u, ".lua", 4u) != 0
        || n[0] == '/') {
        return 0;
    }
    for (size_t i = 0; i + 1u < nn; i++) {
        if (n[i] == '.' && n[i + 1u] == '.' && (i == 0 || n[i - 1u] == '/')
            && (i + 2u == nn || n[i + 2u] == '/')) {
            return 0;
        }
    }
    return 1;
}

// One name of a JSON list, decoded into `out` (MOY_CAT_SCRIPT_MAX): its
// length, or 0 for a value that is no string or too long.
static size_t lua_name(const char *x, const char *xe, char *out) {
    if (*x != '"') {
        return 0;
    }
    size_t n = moy_json_strlen(x, xe);
    if (n == 0 || n >= MOY_CAT_SCRIPT_MAX) {
        return 0;
    }
    moy_json_str(x, xe, out);
    out[n] = 0;
    return n;
}

int moy_cat_lua_order(const moy_cat_entry_t *e, int which, moy_cat_script_fn fn, void *ctx) {
    const char *man = e->man, *mend = e->man + e->man_n;
    const char *main = e->main != NULL && e->main_n ? e->main : "main.lua";
    size_t main_n = e->main != NULL && e->main_n ? e->main_n : 8u;
    char nm[MOY_CAT_SCRIPT_MAX], entry[MOY_CAT_SCRIPT_MAX];
    size_t entry_n = 0;
    if (which == MOY_CAT_LUA_SERVICE) {
        moy_cat_json_t svc = { NULL, NULL };
        if (e->entries.v != NULL && *e->entries.v == '{') {
            svc = field(e->entries.v, e->entries.e, "service");
        }
        entry_n = svc.v != NULL ? lua_name(svc.v, svc.e, entry) : 0;
        if (entry_n == 0 || !lua_script_ok(entry, entry_n)) {
            return 0;
        }
    } else if (!runtime_is(e, "lua")) {
        return 0;
    }
    int given = 0;
    moy_cat_json_t src = field(man, mend, "sources");
    int listed = src.v != NULL && *src.v == '[' && moy_json_truthy(src.v, src.e);
    if (listed) {
        moy_json_iter_t it;
        const char *x, *xe;
        moy_json_iter(&it, src.v, src.e);
        while (moy_json_next(&it, NULL, NULL, &x, &xe)) {
            size_t n = lua_name(x, xe, nm);
            int is_main = n == main_n && memcmp(nm, main, n) == 0;
            if (which == MOY_CAT_LUA_SERVICE) {
                if (is_main) {
                    break;
                }
                if (n == entry_n && memcmp(nm, entry, n) == 0) {
                    continue;
                }
            }
            if (n == 0 || !lua_script_ok(nm, n)) {
                continue;
            }
            if (fn(ctx, nm, n, is_main) != 0) {
                return -1;
            }
            given++;
        }
    }
    if (which == MOY_CAT_LUA_SERVICE) {
        return fn(ctx, entry, entry_n, 0) != 0 ? -1 : given + 1;
    }
    if (!listed && lua_script_ok(main, main_n)) {
        memcpy(nm, main, main_n);
        nm[main_n] = 0;
        return fn(ctx, nm, main_n, 1) != 0 ? -1 : 1;
    }
    return given;
}
