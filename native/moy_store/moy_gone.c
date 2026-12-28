// The list of the carts deleted last: moy_gone.h has the contract.

#include "moy_cold.h"
#include <stdio.h>
#include <string.h>

#include "moy_core.h"
#include "moy_gone.h"
#include "moy_json.h"
#include "moy_shelf.h"

static uint32_t s_gone_seq;

uint32_t moy_gone_seq(void) {
    return __atomic_load_n(&s_gone_seq, __ATOMIC_ACQUIRE);
}

static int gone_int(const char *s, const char *e, const char *key, uint32_t *out) {
    const char *v, *ve;
    int64_t n;
    if (!moy_json_get(s, e, key, &v, &ve) || !moy_json_int(v, ve, &n) || n < 0 || n > 0x7FFFFFFF) {
        return 0;
    }
    *out = (uint32_t)n;
    return 1;
}

int moy_gone_read(const char *root, moy_gone_t *g) {
    char path[MOY_SHELF_PATH];
    const char *v, *ve;
    memset(g, 0, sizeof *g);
    if (!moy_shelf_sibling(root, MOY_GONE_FILE, path, sizeof path)) {
        return MOY_EINVAL;
    }
    int rc = moy_fs_read_file(path, 32u * 1024u, &g->b);
    if (rc != 0) {
        return rc;
    }
    const char *s = moy_json_ws(g->b.p, g->b.p + g->b.n);
    const char *end = g->b.p + g->b.n;
    if (moy_json_valid(g->b.p, g->b.n) == MOY_JSON_OK && s < end && *s == '{'
            && moy_json_get(s, end, "carts", &g->carts, &g->carts_end) && *g->carts == '{'
            && moy_json_get(s, end, "id", &v, &ve) && ve - v == 18 && *v == '"'
            && gone_int(s, end, "n", &g->n) && gone_int(s, end, "from", &g->from) && g->from <= g->n) {
        g->id = v + 1;
        return 0;
    }
    moy_buf_free(&g->b);
    return MOY_FS_NONE;
}

int moy_gone_new(const char *root, const uint8_t id[8]) {
    char path[MOY_SHELF_PATH], text[80], hex[17];
    if (!moy_shelf_sibling(root, MOY_GONE_FILE, path, sizeof path)) {
        return MOY_EINVAL;
    }
    for (int i = 0; i < 8; i++) {
        snprintf(hex + 2 * i, 3, "%02x", id[i]);
    }
    int n = snprintf(text, sizeof text, "{\"id\": \"%s\", \"n\": 0, \"from\": 0, \"carts\": {}}", hex);
    return moy_fs_write(path, text, (size_t)n);
}

// The list with `folder` its newest, into `out` (`cap` bytes): its length, or 0.
static size_t gone_text(const moy_gone_t *g, const char *folder, char *out, size_t cap) {
    const char *k, *ke, *v, *ve;
    uint32_t from = g->from;
    int count = 0, skip;
    moy_json_iter_t it;
    moy_json_iter(&it, g->carts, g->carts_end);
    while (moy_json_next(&it, &k, &ke, &v, &ve)) {
        count += !moy_json_str_is(k, ke, folder, strlen(folder));
    }
    skip = count - (MOY_GONE_KEPT - 1);
    size_t at = (size_t)snprintf(out, cap, "{\"id\": \"%.16s\", \"n\": %u, \"carts\": {",
                                 g->id, (unsigned)(g->n + 1u));
    moy_json_iter(&it, g->carts, g->carts_end);
    while (moy_json_next(&it, &k, &ke, &v, &ve)) {
        int64_t n;
        if (moy_json_str_is(k, ke, folder, strlen(folder)) || !moy_json_int(v, ve, &n)) {
            continue;
        }
        if (skip-- > 0) {               // the oldest stand first
            from = n > (int64_t)from ? (uint32_t)n : from;
            continue;
        }
        if (at + (size_t)(ke - k) + 24u > cap) {
            return 0;
        }
        at += (size_t)snprintf(out + at, cap - at, "%.*s: %u, ", (int)(ke - k), k, (unsigned)n);
    }
    size_t q = moy_json_quote(folder, strlen(folder), out + at, cap - at);
    if (at + q + 48u > cap) {
        return 0;
    }
    at += q;
    return at + (size_t)snprintf(out + at, cap - at, ": %u}, \"from\": %u}",
                                 (unsigned)(g->n + 1u), (unsigned)from);
}

void moy_gone_note(const char *cart) {
    char root[MOY_SHELF_PATH], path[MOY_SHELF_PATH];
    const char *slash = strrchr(cart, '/');
    size_t rn = slash != NULL ? (size_t)(slash - cart) : 0;
    if (rn == 0 || rn >= sizeof root) {
        return;
    }
    memcpy(root, cart, rn);
    root[rn] = '\0';
    if (!moy_shelf_sibling(root, MOY_GONE_FILE, path, sizeof path)) {
        return;
    }
    moy_store_lock();
    moy_gone_t g;
    int rc = moy_gone_read(root, &g);
    if (rc == 0) {
        size_t cap = g.b.n + strlen(slash) * 6u + 128u, n = 0;
        char *t = moy_store_alloc(cap);
        if (t != NULL) {
            n = gone_text(&g, slash + 1, t, cap);
            rc = n ? moy_fs_write(path, t, n) : MOY_EINVAL;
            moy_store_free(t, cap);
        }
        rc = t == NULL ? MOY_ENOMEM : rc;
        moy_buf_free(&g.b);
    }
    if (rc != 0 && rc != MOY_ENOENT) {
        moy_fs_remove(path);            // none: a page fetches all again
    }
    __atomic_add_fetch(&s_gone_seq, 1u, __ATOMIC_ACQ_REL);
    moy_store_unlock();
}

int64_t moy_gone_at(const moy_gone_t *g, const char *at, size_t n) {
    int64_t v;
    if (n < 18u || memcmp(at, g->id, 16) != 0 || at[16] != '.'
            || !moy_json_int(at + 17, at + n, &v) || v < (int64_t)g->from || v > (int64_t)g->n) {
        return -1;
    }
    return v;
}

int moy_gone_since(const moy_gone_t *g, int64_t at, const char *folder) {
    const char *v, *ve;
    int64_t n;
    if (at < 0) {
        return 1;
    }
    return moy_json_get(g->carts, g->carts_end, folder, &v, &ve)
           && (!moy_json_int(v, ve, &n) || n > at);
}
