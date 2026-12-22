// moy_play_cart: a compiled cart's files as its run opens them (moy_play.h,
// THE COMPILED CART'S FILES): the module this console loads, main.wasm's
// head and sha256 and the config as cfg() reads it. One
// body for the run the kernel stopped the VM for (moy_play_stop.c), the run
// with the VM up (moycore's wasm_open) and the console's questions about a
// cart's module (the module `moy_play`).

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_fs.h"
#include "moy_json.h"
#include "moy_kmem.h"
#include "moy_sha256.h"
#include "moy_play.h"
#include "moy_vol.h"

// The task watchdog a long read feeds (native/moy_kernel), weak: a host has none.
void moy_kernel_feed(void);
#pragma weak moy_kernel_feed

#define HEAD_MAX (256u * 1024u)     // main.wasm's head: its sections to memory
#define PIECE 4096u

static int stat_size(const char *p, uint32_t *size) {
    moy_vol_t v;
    const char *rest;
    moy_vol_stat_t st;
    int gated = moy_vol_gate_enter(p);
    int e = moy_vol_at(p, &v, &rest);
    if (e == 0) {
        e = moy_vol_stat(&v, rest, &st);
    }
    moy_vol_gate_leave(gated);
    if (e == 0 && st.is_dir) {
        e = MOY_EISDIR;
    }
    *size = e == 0 ? st.size : 0;
    return e;
}

bool moy_play_cart_module(const char *folder, const char *main, size_t mn, const char *chip,
                     const char *format, moy_play_module_t *m) {
    if (main == NULL || mn == 0) {
        main = "main.wasm";
        mn = 9;
    }
    snprintf(m->main, sizeof(m->main), "%s/%.*s", folder, (int)mn, main);
    m->interp = true;
    m->chip = chip != NULL && format != NULL;
    if (m->chip) {
        size_t sn = mn > 5 && memcmp(main + mn - 5, ".wasm", 5) == 0 ? mn - 5 : mn;
        snprintf(m->module, sizeof(m->module), "%s/%.*s.%s.f%s.aot", folder, (int)sn, main, chip,
                 format);
        m->interp = stat_size(m->module, &m->size) != 0 || m->size == 0;
    }
    if (m->interp) {
        snprintf(m->module, sizeof(m->module), "%s", m->main);
        return stat_size(m->module, &m->size) == 0 && m->size != 0;
    }
    return true;
}

// A file opened for reading inside the bus gate; 0, or the volume's errno.
static int open_read(const char *p, int *gated, moy_vol_file_t **f) {
    moy_vol_t v;
    const char *rest;
    *gated = moy_vol_gate_enter(p);
    *f = NULL;
    int e = moy_vol_at(p, &v, &rest);
    if (e == 0) {
        e = moy_vol_open(&v, rest, MOY_VOL_READ, f);
    }
    return e;
}

static void close_read(int gated, moy_vol_file_t *f) {
    if (f != NULL) {
        moy_vol_close(f);
    }
    moy_vol_gate_leave(gated);
}

// The last head read: its path's hash, and what moy_play_direct answers of it.
static struct {
    uint32_t path;
    bool direct;
} s_head;

static uint32_t path_hash(const char *p) {
    uint32_t h = 2166136261u;
    while (*p) {
        h = (h ^ (uint8_t)*p++) * 16777619u;
    }
    return h ? h : 1u;
}

// Whether the head's import section names moy's blit565: the entry's two
// names as the section spells them, each after its length.
static bool imports_direct(const uint8_t *h, size_t n) {
    static const char ENTRY[] = "\x03" "moy" "\x07" "blit565";
    const size_t len = sizeof(ENTRY) - 1u;
    for (size_t i = 0; i + len <= n; i++) {
        if (h[i] == 3 && memcmp(h + i, ENTRY, len) == 0) {
            return true;
        }
    }
    return false;
}

bool moy_play_direct(const char *p) {
    if (s_head.path != path_hash(p)) {
        uint8_t *h;
        size_t n;
        if (moy_play_head(p, &h, &n) != 0) {
            return true;
        }
        moy_kfree(h);
    }
    return s_head.direct;
}

int moy_play_head(const char *p, uint8_t **head, size_t *len) {
    int gated;
    moy_vol_file_t *f;
    int e = open_read(p, &gated, &f);
    uint32_t size = 0;
    if (e == 0) {
        e = moy_vol_size(f, &size);
    }
    size_t want = size < HEAD_MAX ? size : HEAD_MAX;
    uint8_t *h = e == 0 ? moy_kalloc(want ? want : 1, MOY_LIFE_KEPT, MOY_KMEM_PSRAM) : NULL;
    size_t got = 0;
    if (e == 0 && h == NULL) {
        e = MOY_ENOMEM;
    }
    while (e == 0 && got < want) {
        size_t n = 0;
        e = moy_vol_read(f, h + got, want - got, &n);
        if (e == 0 && n == 0) {
            break;
        }
        got += n;
    }
    close_read(gated, f);
    if (e != 0) {
        moy_kfree(h);
        return e;
    }
    // Sections run in id order: stop after the memory section (5), or at the
    // first section past it. Everything read where the file is no module.
    size_t at = 8, end = got;
    if (got >= 8 && memcmp(h, "\0asm", 4) == 0) {
        while (at < end) {
            uint8_t id = h[at++];
            uint32_t n = 0;
            int shift = 0;
            while (at < end) {
                uint8_t b = h[at++];
                n |= (uint32_t)(b & 0x7F) << shift;
                shift += 7;
                if (!(b & 0x80)) {
                    break;
                }
            }
            if (id > 5) {
                break;
            }
            at = at + n < end ? at + n : end;
            if (id == 5) {
                break;
            }
        }
        got = at;
    }
    s_head.path = path_hash(p);
    s_head.direct = imports_direct(h, got);
    *head = h;
    *len = got;
    return 0;
}

int moy_play_sha(const char *p, char hex[65]) {
    int gated;
    moy_vol_file_t *f;
    int e = open_read(p, &gated, &f);
    uint8_t *buf = e == 0 ? moy_kalloc(PIECE, MOY_LIFE_KEPT, MOY_KMEM_PSRAM) : NULL;
    if (e == 0 && buf == NULL) {
        e = MOY_ENOMEM;
    }
    moy_sha256_t s;
    moy_sha256_init(&s);
    while (e == 0) {
        size_t n = 0;
        e = moy_vol_read(f, buf, PIECE, &n);
        if (e != 0 || n == 0) {
            break;
        }
        moy_sha256_update(&s, buf, n);
        if (moy_kernel_feed != NULL) {
            moy_kernel_feed();
        }
    }
    uint8_t d[32];
    moy_sha256_final(&s, d);
    moy_kfree(buf);
    close_read(gated, f);
    static const char digits[] = "0123456789abcdef";
    for (int i = 0; i < 32; i++) {
        hex[2 * i] = digits[d[i] >> 4];
        hex[2 * i + 1] = digits[d[i] & 15];
    }
    hex[64] = 0;
    return e;
}

int moy_play_retry(const char *err) {
    if (strncmp(err, "refused: bad signature", 22) == 0
        || strncmp(err, "refused: malformed signature", 28) == 0
        || strstr(err, "at that type") != NULL
        || strncmp(err, "out of memory", 13) == 0) {
        return MOY_PLAY_INTERP_NONE;
    }
    return strncmp(err, "refused: unsigned module", 24) == 0 ? MOY_PLAY_INTERP_UNSIGNED
           : strstr(err, "resolve symbol ") != NULL ? MOY_PLAY_INTERP_FIRMWARE
           : MOY_PLAY_INTERP_MISSING;
}

// config.json as cfg() reads it (runtime/run/lua_ext.py's cfg_blob): sorted by
// key, a string without its quotes, a boolean as 1/0, an int as Python's %d,
// another number as %.7g; anything else is no value.
typedef struct {
    const char *k, *ke, *v, *ve;
} cfg_row_t;

static int cfg_cmp(const void *a, const void *b) {
    const cfg_row_t *x = a, *y = b;
    char kx[64], ky[64];
    size_t nx = moy_json_strlen(x->k, x->ke), ny = moy_json_strlen(y->k, y->ke);
    if (nx >= sizeof(kx) || ny >= sizeof(ky)) {
        return nx < ny ? -1 : nx > ny;
    }
    moy_json_str(x->k, x->ke, kx);
    moy_json_str(y->k, y->ke, ky);
    size_t n = nx < ny ? nx : ny;
    int c = memcmp(kx, ky, n);
    return c ? c : (nx < ny ? -1 : nx > ny);
}

size_t moy_play_cfg(const char *folder, char *out, size_t cap) {
    char p[224];
    snprintf(p, sizeof(p), "%s/config.json", folder);
    moy_buf_t b = {0};
    int gated = moy_vol_gate_enter(p);
    int e = moy_fs_read_file(p, cap, &b);
    moy_vol_gate_leave(gated);
    if (e != 0) {
        return 0;
    }
    cfg_row_t rows[64];
    int n = 0;
    moy_json_iter_t it;
    const char *s = b.p, *end = b.p + b.n;
    s = moy_json_ws(s, end);
    if (s < end && *s == '{') {
        moy_json_iter(&it, s, end);
        cfg_row_t r;
        while (n < 64 && moy_json_next(&it, &r.k, &r.ke, &r.v, &r.ve)) {
            rows[n++] = r;
        }
    }
    qsort(rows, (size_t)n, sizeof(rows[0]), cfg_cmp);
    size_t len = 0;
    for (int i = 0; i < n; i++) {
        char val[64];
        size_t vn = 0;
        int kind = moy_json_kind(rows[i].v, rows[i].ve);
        int64_t iv;
        if (kind == MOY_JSON_TRUE || kind == MOY_JSON_FALSE) {
            vn = (size_t)snprintf(val, sizeof(val), "%d", kind == MOY_JSON_TRUE);
        } else if (kind == MOY_JSON_INT && moy_json_int(rows[i].v, rows[i].ve, &iv) == 1) {
            // %ld, not %lld: the boards' C library formats no long long.
            if (iv >= INT32_MIN && iv <= INT32_MAX) {
                vn = (size_t)snprintf(val, sizeof(val), "%ld", (long)iv);
            } else {
                vn = (size_t)(rows[i].ve - rows[i].v);    // as config.json spells it
                if (vn >= sizeof(val)) {
                    continue;
                }
                memcpy(val, rows[i].v, vn);
            }
        } else if (kind == MOY_JSON_FLOAT) {
            char t[48];
            size_t tn = (size_t)(rows[i].ve - rows[i].v);
            if (tn >= sizeof(t)) {
                continue;
            }
            memcpy(t, rows[i].v, tn);
            t[tn] = 0;
            vn = (size_t)snprintf(val, sizeof(val), "%.7g", strtod(t, NULL));
        } else if (kind == MOY_JSON_STR) {
            vn = moy_json_strlen(rows[i].v, rows[i].ve);
        } else {
            continue;
        }
        size_t kn = moy_json_strlen(rows[i].k, rows[i].ke);
        if (len + kn + vn + 2 > cap) {
            break;
        }
        moy_json_str(rows[i].k, rows[i].ke, out + len);
        len += kn;
        out[len++] = 0;
        if (kind == MOY_JSON_STR) {
            moy_json_str(rows[i].v, rows[i].ve, out + len);
        } else {
            memcpy(out + len, val, vn);
        }
        len += vn;
        out[len++] = 0;
    }
    moy_buf_free(&b);
    return len;
}
