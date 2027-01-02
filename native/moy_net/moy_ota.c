// The updater and its client (moy_ota.h). Pure C over the platform's
// connection and slot (moy_net_port.c): no board test in this file.

#include "moy_cold.h"
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_codec.h"
#include "moy_fetch.h"
#include "moy_json.h"
#include "moy_net.h"
#include "moy_ota.h"
#if __has_include("moy_vol.h")
#include "moy_vol.h"
#define FILE_SINK 1
#else
#define FILE_SINK 0
#endif
#pragma weak moy_c6_ota_begin
#pragma weak moy_c6_ota_write
#pragma weak moy_c6_ota_end
#pragma weak moy_c6_ota_activate

// -- a URL and a response head ----------------------------------------------------------

int moy_url_parse(const char *url, int *tls, char *host, size_t host_cap,
                  uint16_t *port, const char **path) {
    const char *p;
    if (strncmp(url, "https://", 8) == 0) {
        *tls = 1;
        *port = 443;
        p = url + 8;
    } else if (strncmp(url, "http://", 7) == 0) {
        *tls = 0;
        *port = 80;
        p = url + 7;
    } else {
        return -1;
    }
    const char *slash = strchr(p, '/');
    const char *end = slash != NULL ? slash : p + strlen(p);
    const char *colon = memchr(p, ':', (size_t)(end - p));
    const char *hend = colon != NULL ? colon : end;
    size_t hn = (size_t)(hend - p);
    if (hn == 0 || hn >= host_cap) {
        return -1;
    }
    memcpy(host, p, hn);
    host[hn] = '\0';
    if (colon != NULL) {
        uint32_t v = 0;
        const char *d = colon + 1;
        if (d == end) {
            return -1;
        }
        for (; d < end; d++) {
            if (*d < '0' || *d > '9') {
                return -1;
            }
            v = v * 10u + (uint32_t)(*d - '0');
            if (v > 65535u) {
                return -1;
            }
        }
        if (v == 0) {
            return -1;
        }
        *port = (uint16_t)v;
    }
    *path = slash != NULL ? slash : "/";
    return 0;
}

static int lower(int c) {
    return c >= 'A' && c <= 'Z' ? c + 32 : c;
}

static int name_is(const char *s, size_t n, const char *want) {
    size_t w = strlen(want);
    if (n != w) {
        return 0;
    }
    for (size_t i = 0; i < n; i++) {
        if (lower((unsigned char)s[i]) != want[i]) {
            return 0;
        }
    }
    return 1;
}

static int is_ws(char c) {
    return c == ' ' || c == '\t';
}

// -- the keys and the signature -------------------------------------------------------------

// device/moy_ota.py's OTA_PUBLIC_KEYS, exponent 65537 (tests/test_ota_signing.py
// holds the two to each other).
static const char *const KEYS_HEX[] = {
    "cde3f291071ec24c5c24af208757caf7d06a7f70a42c35435586d3a4d6b20c70"
    "e0f5dadb9b4405eae83e1d86f1410b730d8f59dba0eba47159e6ac60b91c13e9"
    "83da56f5867f8540242bcdb0b9f5c2b9b5bafd1959dddefe7cf42ec75ad92140"
    "fb18eaee715e22eb80754b45f3d4848ed06e8d8d49652da0c3239afced318c69"
    "50b6e55639970340353f32354d4f2537486c89f8129a0553c0c18391be95f73e"
    "e30c0c98decf20ad04abd7c7b74b68bc102502bf9b98f07d22b8fe459ebf2580"
    "2abf721b362b96000eeb8056e8308d45d1d5346cec1434992af3c80abce02366"
    "1aaddd9580585a52a27906314d5d0f71177487a9089e63cf77a79b40b328ec19",
    // Last, and a compiled module's alone (tools/bench_keys.py): a manifest and
    // an index are checked under the keys before it.
    #ifdef MOY_OTA_BENCH_KEY
    MOY_OTA_BENCH_KEY,
    #endif
};
#define NMODULE_KEYS ((int)(sizeof(KEYS_HEX) / sizeof(KEYS_HEX[0])))
#ifdef MOY_OTA_BENCH_KEY
#define NKEYS (NMODULE_KEYS - 1)
#else
#define NKEYS NMODULE_KEYS
#endif

// `n` hex digits, right-aligned into `out` (`cap` bytes, big-endian): 0, or -1
// for a digit that is not one or a number wider than `cap`.
static int hex_to(const char *s, size_t n, uint8_t *out, size_t cap) {
    while (n > 0 && *s == '0') {
        s++;
        n--;
    }
    if ((n + 1u) / 2u > cap) {
        return -1;
    }
    memset(out, 0, cap);
    for (size_t i = 0; i < n; i++) {
        int v = moy_hex_value((unsigned char)s[n - 1u - i]);
        if (v < 0) {
            return -1;
        }
        out[cap - 1u - i / 2u] |= (uint8_t)(i & 1u ? v << 4 : v);
    }
    return 0;
}

int moy_ota_key_hex(const char *hex, size_t n, moy_ota_key_t *out) {
    if (hex_to(hex, n, out->n, MOY_OTA_KEY_BYTES) != 0 || (out->n[MOY_OTA_KEY_BYTES - 1] & 1u) == 0
        || out->n[0] == 0) {
        return -1;
    }
    return 0;
}

int moy_ota_keys(void) {
    return NKEYS;
}

// Key `i` of all that are baked, the bench key among them.
static const moy_ota_key_t *baked_key(int i) {
    static moy_ota_key_t *keys;             // kernel memory, decoded once
    if (keys == NULL) {
        keys = moy_net_alloc_lasting(sizeof(moy_ota_key_t) * NMODULE_KEYS);
        if (keys == NULL) {
            return NULL;
        }
        for (int k = 0; k < NMODULE_KEYS; k++) {
            hex_to(KEYS_HEX[k], strlen(KEYS_HEX[k]), keys[k].n, MOY_OTA_KEY_BYTES);
        }
    }
    return &keys[i];
}

const moy_ota_key_t *moy_ota_key(int i) {
    return i < 0 || i >= NKEYS ? NULL : baked_key(i);
}

#define LIMBS (MOY_OTA_KEY_BYTES / 4)

typedef struct {
    uint32_t n[LIMBS], r2[LIMBS], a[LIMBS], x[LIMBS], t[LIMBS + 2];
    uint32_t n0;
} mont_t;

static void limbs_of(uint32_t *l, const uint8_t *be) {
    for (int i = 0; i < LIMBS; i++) {
        const uint8_t *p = be + MOY_OTA_KEY_BYTES - 4 * (i + 1);
        l[i] = (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
    }
}

static int cmp_limbs(const uint32_t *a, const uint32_t *b) {
    for (int i = LIMBS - 1; i >= 0; i--) {
        if (a[i] != b[i]) {
            return a[i] < b[i] ? -1 : 1;
        }
    }
    return 0;
}

static void sub_limbs(uint32_t *a, const uint32_t *b) {
    uint64_t borrow = 0;
    for (int i = 0; i < LIMBS; i++) {
        uint64_t d = (uint64_t)a[i] - b[i] - borrow;
        a[i] = (uint32_t)d;
        borrow = (d >> 63) & 1u;
    }
}

// out = a * b / R mod n (CIOS); out may alias a or b.
static void mont_mul(mont_t *m, uint32_t *out, const uint32_t *a, const uint32_t *b) {
    uint32_t *t = m->t;
    memset(t, 0, sizeof(m->t));
    for (int i = 0; i < LIMBS; i++) {
        uint64_t c = 0;
        for (int j = 0; j < LIMBS; j++) {
            uint64_t s = (uint64_t)a[j] * b[i] + t[j] + c;
            t[j] = (uint32_t)s;
            c = s >> 32;
        }
        uint64_t s = (uint64_t)t[LIMBS] + c;
        t[LIMBS] = (uint32_t)s;
        t[LIMBS + 1] = (uint32_t)(s >> 32);
        uint32_t u = t[0] * m->n0;
        c = ((uint64_t)u * m->n[0] + t[0]) >> 32;
        for (int j = 1; j < LIMBS; j++) {
            s = (uint64_t)u * m->n[j] + t[j] + c;
            t[j - 1] = (uint32_t)s;
            c = s >> 32;
        }
        s = (uint64_t)t[LIMBS] + c;
        t[LIMBS - 1] = (uint32_t)s;
        t[LIMBS] = t[LIMBS + 1] + (uint32_t)(s >> 32);
    }
    if (t[LIMBS] != 0 || cmp_limbs(t, m->n) >= 0) {
        sub_limbs(t, m->n);
    }
    memcpy(out, t, LIMBS * 4);
}

// sig^65537 mod n into `out` (big-endian): 0, or -1 when sig >= n or n is even.
static int rsa_public(const uint8_t *n_be, const uint8_t *sig_be, uint8_t *out) {
    mont_t *m = moy_net_alloc(sizeof(mont_t));
    if (m == NULL) {
        return -1;
    }
    int rc = -1;
    limbs_of(m->n, n_be);
    limbs_of(m->a, sig_be);
    if ((m->n[0] & 1u) == 0 || cmp_limbs(m->a, m->n) >= 0) {
        goto done;
    }
    uint32_t inv = 1;                       // n^-1 mod 2^32 by Newton
    for (int i = 0; i < 5; i++) {
        inv *= 2u - m->n[0] * inv;
    }
    m->n0 = (uint32_t)(0u - inv);
    // R^2 mod n: 1 doubled 2 * 32 * LIMBS times.
    memset(m->r2, 0, sizeof(m->r2));
    m->r2[0] = 1;
    for (int i = 0; i < 2 * 32 * LIMBS; i++) {
        uint32_t carry = m->r2[LIMBS - 1] >> 31;
        for (int j = LIMBS - 1; j > 0; j--) {
            m->r2[j] = m->r2[j] << 1 | m->r2[j - 1] >> 31;
        }
        m->r2[0] <<= 1;
        if (carry || cmp_limbs(m->r2, m->n) >= 0) {
            sub_limbs(m->r2, m->n);
        }
    }
    mont_mul(m, m->a, m->a, m->r2);         // sig in Montgomery form
    memcpy(m->x, m->a, sizeof(m->x));
    for (int i = 0; i < 16; i++) {
        mont_mul(m, m->x, m->x, m->x);
    }
    mont_mul(m, m->x, m->x, m->a);          // sig^65537, Montgomery form
    memset(m->r2, 0, sizeof(m->r2));
    m->r2[0] = 1;
    mont_mul(m, m->x, m->x, m->r2);         // out of it
    for (int i = 0; i < LIMBS; i++) {
        uint8_t *p = out + MOY_OTA_KEY_BYTES - 4 * (i + 1);
        p[0] = (uint8_t)(m->x[i] >> 24);
        p[1] = (uint8_t)(m->x[i] >> 16);
        p[2] = (uint8_t)(m->x[i] >> 8);
        p[3] = (uint8_t)m->x[i];
    }
    rc = 0;
done:
    moy_net_free(m);
    return rc;
}

static const uint8_t SHA256_DER[19] = {
    0x30, 0x31, 0x30, 0x0d, 0x06, 0x09, 0x60, 0x86, 0x48, 0x01, 0x65,
    0x03, 0x04, 0x02, 0x01, 0x05, 0x00, 0x04, 0x20,
};

int moy_ota_verify(const void *payload, size_t n, const char *sig_hex,
                   size_t sig_n, const moy_ota_key_t *keys, int nkeys) {
    uint8_t digest[32];
    moy_net_sha256(payload, n, digest);
    return moy_ota_verify_digest(digest, sig_hex, sig_n, keys, nkeys);
}

// Whether the MOY_OTA_KEY_BYTES of `sig` are a signature by one of `keys`
// (`nkeys` of them; NULL: the first `nkeys` baked ones) over `digest`, or with
// none over any digest: its padding is compared either way.
static int signed_by(const uint8_t *sig, const uint8_t *digest, const moy_ota_key_t *keys,
                     int nkeys) {
    const size_t k = MOY_OTA_KEY_BYTES, tail = sizeof(SHA256_DER) + 32u;
    uint8_t *want = nkeys > 0 ? moy_net_alloc(2 * k) : NULL;
    if (want == NULL) {
        return 0;
    }
    uint8_t *got = want + k;
    want[0] = 0x00;
    want[1] = 0x01;
    memset(want + 2, 0xff, k - tail - 3u);
    want[k - tail - 1u] = 0x00;
    memcpy(want + k - tail, SHA256_DER, sizeof(SHA256_DER));
    if (digest != NULL) {
        memcpy(want + k - 32u, digest, 32u);
    }
    int ok = 0;
    for (int i = 0; i < nkeys && !ok; i++) {
        const moy_ota_key_t *key = keys != NULL ? &keys[i] : baked_key(i);
        ok = key != NULL && rsa_public(key->n, sig, got) == 0
             && memcmp(got, want, digest != NULL ? k : k - 32u) == 0;
    }
    moy_net_free(want);
    return ok;
}

int moy_ota_verify_digest(const uint8_t digest[32], const char *sig_hex, size_t sig_n,
                          const moy_ota_key_t *keys, int nkeys) {
    uint8_t *sig = sig_hex != NULL && sig_n != 0 ? moy_net_alloc(MOY_OTA_KEY_BYTES) : NULL;
    if (sig == NULL) {
        return 0;
    }
    int ok = hex_to(sig_hex, sig_n, sig, MOY_OTA_KEY_BYTES) == 0
             && signed_by(sig, digest, keys, keys != NULL ? nkeys : NKEYS);
    moy_net_free(sig);
    return ok;
}

int moy_ota_signed_tail(const uint8_t *tail, size_t n, const moy_ota_key_t *keys, int nkeys) {
    const size_t magic = sizeof(MOY_OTA_MODULE_MAGIC) - 1;
    if (n < MOY_OTA_TAIL || memcmp(tail + n - magic, MOY_OTA_MODULE_MAGIC, magic) != 0) {
        return 0;
    }
    const uint8_t *lp = tail + n - magic - 4;
    size_t k = lp[0] | (size_t)lp[1] << 8 | (size_t)lp[2] << 16 | (size_t)lp[3] << 24;
    return k == MOY_OTA_KEY_BYTES && signed_by(lp - k, NULL, keys, keys != NULL ? nkeys : NMODULE_KEYS);
}

const char *moy_ota_admit_module(const uint8_t *file, size_t len, const char *scheme,
                                 const char *chip, int consented, const moy_ota_key_t *keys,
                                 int nkeys, size_t *module_len) {
    const size_t magic = sizeof(MOY_OTA_MODULE_MAGIC) - 1;
    *module_len = len;
    if (len < magic + 4 || memcmp(file + len - magic, MOY_OTA_MODULE_MAGIC, magic) != 0) {
        return consented ? NULL : MOY_OTA_MODULE_UNSIGNED;
    }
    const uint8_t *lp = file + len - magic - 4;
    size_t k = lp[0] | (size_t)lp[1] << 8 | (size_t)lp[2] << 16 | (size_t)lp[3] << 24;
    if (k < 64 || k > 1024 || k > len - magic - 4) {
        return "malformed signature";
    }
    size_t n = len - magic - 4 - k;
    *module_len = n;
    uint8_t digest[32];
    moy_net_sha256(file, n, digest);
    static const char hex[] = "0123456789abcdef";
    char text[160];
    int tl = snprintf(text, sizeof text - 64, "%s\n%s\n%u\n", scheme, chip, (unsigned)n);
    if (tl < 0 || (size_t)tl >= sizeof text - 64) {
        return "bad signature";
    }
    for (int i = 0; i < 32; i++) {
        text[tl++] = hex[digest[i] >> 4];
        text[tl++] = hex[digest[i] & 15];
    }
    moy_net_sha256(text, (size_t)tl, digest);
    return k == MOY_OTA_KEY_BYTES
           && signed_by(lp - k, digest, keys, keys != NULL ? nkeys : NMODULE_KEYS)
           ? NULL : "bad signature";
}

// -- the manifest ---------------------------------------------------------------------------

// The object's `key` as Python's `m.get(key) or ""` formats under "%s": a
// string's text (lowercased with `low`) or "" for a falsy value. -1 for a
// truthy value that is not a string.
static int field_str(const char *o, const char *oe, const char *key, int low,
                     char *out, size_t cap, size_t *n) {
    const char *v, *ve;
    *n = 0;
    if (!moy_json_get(o, oe, key, &v, &ve) || !moy_json_truthy(v, ve)) {
        return 0;
    }
    if (moy_json_kind(v, ve) != MOY_JSON_STR) {
        return -1;
    }
    size_t len = moy_json_strlen(v, ve);
    if (len >= cap) {
        return -1;
    }
    *n = moy_json_str(v, ve, out);
    if (low) {
        for (size_t i = 0; i < *n; i++) {
            out[i] = (char)lower((unsigned char)out[i]);
        }
    }
    return 0;
}

// Python's `int(m.get(key) or 0)`: 0 and the value, or -1 when int() raises
// or the value is past 64 bits.
static int field_int(const char *o, const char *oe, const char *key, int64_t *out) {
    const char *v, *ve;
    *out = 0;
    if (!moy_json_get(o, oe, key, &v, &ve) || !moy_json_truthy(v, ve)) {
        return 0;
    }
    return moy_json_int(v, ve, out) == 1 ? 0 : -1;
}

#define FIELD_MAX 160

// A decimal and a newline into `out` (24 bytes): its length. Not printf, whose
// 64-bit conversion a board's newlib may not carry.
static size_t dec_line(int64_t v, char *out) {
    char tmp[24];
    size_t n = 0, k = 0;
    uint64_t u = v < 0 ? (uint64_t)0 - (uint64_t)v : (uint64_t)v;
    do {
        tmp[n++] = (char)('0' + (int)(u % 10u));
        u /= 10u;
    } while (u != 0);
    if (v < 0) {
        out[k++] = '-';
    }
    while (n > 0) {
        out[k++] = tmp[--n];
    }
    out[k++] = '\n';
    return k;
}

static size_t put(char *out, size_t cap, size_t at, const char *s, size_t n) {
    if (at < cap) {
        memcpy(out + at, s, at + n <= cap ? n : cap - at);
    }
    return at + n;
}

// The three signed texts: the app's, the c6 block's and the installer block's.
enum { CANON_APP, CANON_C6, CANON_INSTALLER };

static size_t canonical(const char *obj, size_t n, int kind, char *out, size_t cap) {
    const char *oe = obj + n;
    const char *o = moy_json_ws(obj, oe);
    const char *end = moy_json_value(o, oe, 0);
    if (end == NULL || moy_json_kind(o, end) != MOY_JSON_OBJ) {
        return (size_t)-1;
    }
    char f[FIELD_MAX], num[24];
    size_t fn, at = 0;
    int64_t version, size;
    const char *c = o, *ce = end;
    if (kind != CANON_APP) {
        const char *v, *ve;
        static const char empty[] = "{}";
        if (moy_json_get(o, end, kind == CANON_C6 ? "c6" : "installer", &v, &ve)
                && moy_json_truthy(v, ve)) {
            if (moy_json_kind(v, ve) != MOY_JSON_OBJ) {
                return (size_t)-1;
            }
            c = v;
            ce = ve;
        } else {
            c = empty;
            ce = empty + 2;
        }
    }
    static const char *const SCHEME[] = {"moybyte-ota-v2\n", "moybyte-c6-v2\n",
                                         "moybyte-installer-v1\n"};
    at = put(out, cap, at, SCHEME[kind], strlen(SCHEME[kind]));
    if (field_str(o, end, "board", 0, f, sizeof(f), &fn) != 0) {
        return (size_t)-1;
    }
    at = put(out, cap, at, f, fn);
    at = put(out, cap, at, "\n", 1);
    if (kind != CANON_C6) {
        // the app's channel, the installer's version string
        if (field_str(kind == CANON_APP ? o : c, kind == CANON_APP ? end : ce,
                      kind == CANON_APP ? "channel" : "speaks", 0, f, sizeof(f), &fn) != 0) {
            return (size_t)-1;
        }
        at = put(out, cap, at, f, fn);
        at = put(out, cap, at, "\n", 1);
    }
    if (kind != CANON_INSTALLER) {
        if (field_int(c, ce, "version", &version) != 0) {
            return (size_t)-1;
        }
        at = put(out, cap, at, num, dec_line(version, num));
    }
    if (field_int(c, ce, "size", &size) != 0) {
        return (size_t)-1;
    }
    at = put(out, cap, at, num, dec_line(size, num));
    if (field_str(c, ce, "sha256", 1, f, sizeof(f), &fn) != 0) {
        return (size_t)-1;
    }
    at = put(out, cap, at, f, fn);
    if (kind == CANON_C6) {
        // the ESP-Hosted version the radio's image speaks: what decides
        // whether an installer keeps its network (device/moy_ota_c6.py)
        if (field_str(c, ce, "hosted", 0, f, sizeof(f), &fn) != 0) {
            return (size_t)-1;
        }
        at = put(out, cap, at, "\n", 1);
        at = put(out, cap, at, f, fn);
    }
    return at;
}

size_t moy_ota_canonical(const char *obj, size_t n, char *out, size_t cap) {
    return canonical(obj, n, CANON_APP, out, cap);
}

size_t moy_ota_canonical_c6(const char *obj, size_t n, char *out, size_t cap) {
    return canonical(obj, n, CANON_C6, out, cap);
}

size_t moy_ota_canonical_installer(const char *obj, size_t n, char *out, size_t cap) {
    return canonical(obj, n, CANON_INSTALLER, out, cap);
}

static void say(char *why, size_t cap, const char *s) {
    if (why != NULL && cap > 0) {
        snprintf(why, cap, "%s", s);
    }
}

// The signature member `name` checked against `canon` under the policy: OK,
// or ERR with `bad` or `unsigned_` as the reason.
static int judge_sig(const char *o, const char *oe, const char *name,
                     const char *canon, size_t canon_n, int require_sig,
                     const moy_ota_key_t *keys, int nkeys, const char *bad,
                     const char *unsigned_, char *why, size_t why_cap) {
    const char *v, *ve;
    if (moy_json_get(o, oe, name, &v, &ve) && moy_json_truthy(v, ve)) {
        int ok = 0;
        if (moy_json_kind(v, ve) == MOY_JSON_STR && ve - v - 2 <= 2 * MOY_OTA_KEY_BYTES) {
            ok = moy_ota_verify(canon, canon_n, v + 1, (size_t)(ve - v - 2), keys, nkeys);
        }
        if (!ok) {
            say(why, why_cap, bad);
            return MOY_OTA_ERR;
        }
        return MOY_OTA_OK;
    }
    if (require_sig) {
        say(why, why_cap, unsigned_);
        return MOY_OTA_ERR;
    }
    return MOY_OTA_OK;
}

static int judge(const char *text, size_t n, int kind, const char *board,
                 int require_sig, const moy_ota_key_t *keys, int nkeys,
                 char *why, size_t why_cap) {
    const char *te = text + n;
    const char *o = moy_json_ws(text, te);
    const char *end = moy_json_value(o, te, 0);
    if (end == NULL || moy_json_ws(end, te) != te || moy_json_kind(o, end) != MOY_JSON_OBJ) {
        say(why, why_cap, "bad manifest");
        return MOY_OTA_ERR;
    }
    if (kind == CANON_APP && board != NULL) {
        char f[FIELD_MAX];
        size_t fn;
        if (field_str(o, end, "board", 0, f, sizeof(f), &fn) != 0
            || (fn > 0 && (fn != strlen(board) || memcmp(f, board, fn) != 0))) {
            say(why, why_cap, "wrong board");
            return MOY_OTA_ERR;
        }
    }
    static const char *const SIG[] = {"sig", "c6_sig2", "installer_sig"};
    static const char *const SHAPE[] = {"bad manifest", "bad c6 version", "bad installer block"};
    static const char *const BAD[] = {"bad signature", "bad c6 signature",
                                      "bad installer signature"};
    static const char *const NONE[] = {"unsigned update", "unsigned c6 image",
                                       "unsigned installer"};
    char canon[3 * FIELD_MAX + 96];
    size_t cn = canonical(o, (size_t)(end - o), kind, canon, sizeof(canon));
    if (cn == (size_t)-1 || cn > sizeof(canon)) {
        say(why, why_cap, SHAPE[kind]);
        return MOY_OTA_ERR;
    }
    return judge_sig(o, end, SIG[kind], canon, cn, require_sig, keys, nkeys, BAD[kind],
                     NONE[kind], why, why_cap);
}

void moy_ota_release_url(char *out, size_t cap, const char *channel, const char *board) {
    snprintf(out, cap, MOY_OTA_RELEASES "%s/latest-%s.json",
             strcmp(channel, "unstable") == 0 ? "firmware-beta" : "firmware-latest", board);
}

int moy_ota_judge(const char *text, size_t n, const char *board,
                  int require_sig, const moy_ota_key_t *keys, int nkeys,
                  char *why, size_t why_cap) {
    return judge(text, n, CANON_APP, board, require_sig, keys, nkeys, why, why_cap);
}

int moy_ota_judge_c6(const char *text, size_t n, int require_sig,
                     const moy_ota_key_t *keys, int nkeys, char *why,
                     size_t why_cap) {
    return judge(text, n, CANON_C6, NULL, require_sig, keys, nkeys, why, why_cap);
}

int moy_ota_judge_installer(const char *text, size_t n, int require_sig,
                            const moy_ota_key_t *keys, int nkeys, char *why,
                            size_t why_cap) {
    return judge(text, n, CANON_INSTALLER, NULL, require_sig, keys, nkeys, why, why_cap);
}

int moy_installer_says(const uint8_t *image, size_t n, const char *speaks) {
    static const uint8_t magic[4] = {0x32, 0x54, 0xCD, 0xAB};
    if (n < 0x70 || image[0] != 0xE9 || memcmp(image + 0x20, magic, 4) != 0
        || strncmp((const char *)image + 0x50, "moy_installer", 32) != 0) {
        return -22;                     // EINVAL
    }
    return strncmp((const char *)image + 0x30, speaks, 32) == 0 ? 0 : -74;   // EBADMSG
}

int moy_installer_speaks_of(const char *version) {
    if (strncmp(version, "moyinst1", 8) != 0) {
        return 0;
    }
    int got = 0;
    if (strstr(version, " card") != NULL) {
        got |= MOY_INSTALLER_CARD;
    }
    if (strstr(version, " net") != NULL) {
        got |= MOY_INSTALLER_NET;
    }
    const char *h = strstr(version, " hosted=");
    if (h != NULL) {
        got |= (atoi(h + 8) & 0xff) << 8;
    }
    return got;
}

// -- the layout -------------------------------------------------------------------------------

// A table's row into the id's hash: 1 when it was an entry, 0 where the
// entries end (ESP_PARTITION_MAGIC, 0x50AA, little-endian).
static int layout_row(moy_sha256_t *s, const uint8_t *row) {
    if (row[0] != 0xAA || row[1] != 0x50) {
        return 0;
    }
    moy_sha256_update(s, row, MOY_OTA_TABLE_ROW);
    return 1;
}

static void layout_hex(moy_sha256_t *s, char *out) {
    static const char hex[] = "0123456789abcdef";
    uint8_t d[32];
    moy_sha256_final(s, d);
    for (int i = 0; i < MOY_OTA_LAYOUT_HEX / 2; i++) {
        out[2 * i] = hex[d[i] >> 4];
        out[2 * i + 1] = hex[d[i] & 15];
    }
    out[MOY_OTA_LAYOUT_HEX] = '\0';
}

// The id's end: the area's row where there is one, then the hex.
static void layout_end(moy_sha256_t *s, int area, char *out) {
    if (area) {
        uint8_t row[MOY_OTA_TABLE_ROW] = MOY_OTA_AREA_ROW;
        moy_sha256_update(s, row, sizeof(row));
    }
    layout_hex(s, out);
}

int moy_ota_layout_of(const uint8_t *table, size_t n, int area,
                      char out[MOY_OTA_LAYOUT_HEX + 1]) {
    moy_sha256_t s;
    moy_sha256_init(&s);
    size_t at = 0;
    while (at + MOY_OTA_TABLE_ROW <= n && layout_row(&s, table + at)) {
        at += MOY_OTA_TABLE_ROW;
    }
    if (at == 0) {
        return -1;
    }
    layout_end(&s, area, out);
    return 0;
}

int moy_ota_layout(char out[MOY_OTA_LAYOUT_HEX + 1]) {
    moy_sha256_t s;
    moy_sha256_init(&s);
    uint8_t row[MOY_OTA_TABLE_ROW];
    uint32_t at = 0;
    while (at < MOY_OTA_TABLE_MAX && moy_table_read(at, row, sizeof(row)) == 0
           && layout_row(&s, row)) {
        at += MOY_OTA_TABLE_ROW;
    }
    if (at == 0) {
        return -1;
    }
    layout_end(&s, moy_store_area(), out);
    return 0;
}

int moy_ota_needs(const char *text, size_t n, const char *running, int has_slot) {
    const char *te = text + n;
    const char *o = moy_json_ws(text, te);
    const char *end = moy_json_value(o, te, 0);
    char f[FIELD_MAX];
    size_t fn = 0;
    if (running != NULL && end != NULL && moy_json_kind(o, end) == MOY_JSON_OBJ
        && field_str(o, end, "layout", 1, f, sizeof(f), &fn) == 0 && fn > 0
        && (fn != strlen(running) || memcmp(f, running, fn) != 0)) {
        return MOY_OTA_FRESH;
    }
    return has_slot ? MOY_OTA_OK : MOY_OTA_CABLE;
}

// -- the client ---------------------------------------------------------------------------------

#define URL_MAX 4096
#define EIO_ 5
#define EINVAL_ 22
#define EACCES_ 13
#define EBADF_ 9
#define ENOMEM_ 12

typedef struct {
    uint16_t gen;
    uint8_t open;
    uint8_t keep;                   // THE POOL: the connection outlives this response
    uint8_t sized;                  // its body ends with its `left`, whether the server closes or not
    uint8_t mode;                   // MOY_CONN_*: with host and port, the pool's key
    uint16_t port;
    uint8_t part;                   // a transfer-coded body's: CH_*, where in its chunks it is
    uint32_t left;                  // a sized response's body bytes still on the connection; a chunk's
    void *conn;
    char *head;                     // the head, then the body's first bytes
    size_t cap;                     // head's bytes: MOY_HTTPC_HEAD_FIRST, doubled while one needs it
    size_t head_n;                  // the final response's head
    size_t rest, rest_n;            // the body bytes still in `head`
    char host[MOY_URL_HOST_MAX];
    char named[8];                  // ":port" where it is not the scheme's own, else ""
} client_t;

#define VM_SLOTS (MOY_HTTPC_SLOTS - 3)  // the first; the worker's, the media service's two
static client_t *s_cl;                  // MOY_HTTPC_SLOTS of them, kernel memory

enum { CH_NONE = 0, CH_SIZE, CH_EXT, CH_DATA, CH_GAP, CH_TRAIL, CH_LINE, CH_LAST };

// -- THE POOL (moy_ota.h) --

typedef struct {
    void *conn;                     // NULL: a free row
    uint32_t at;                    // moy_net_ms when it was kept
    uint32_t seq;                   // the order rows were kept in: the oldest goes first
    uint16_t port;
    uint8_t mode;
    char host[MOY_URL_HOST_MAX];
} kept_t;

static kept_t *s_kept;                  // MOY_HTTPC_POOL of them, after s_cl
static uint32_t s_kept_seq;

// The pool's lock, the lease table's (moy_lease.h, weak: an image without the
// table has one client task). The VM's task, the fetch worker, the media
// service and the reaper's timer take and give under it; a connection is
// closed outside it.
void moy_lease_lock(void);
void moy_lease_unlock(void);
#pragma weak moy_lease_lock
#pragma weak moy_lease_unlock

static void pool_lock(void) {
    if (moy_lease_lock != NULL) {
        moy_lease_lock();
    }
}

static void pool_unlock(void) {
    if (moy_lease_unlock != NULL) {
        moy_lease_unlock();
    }
}

// Under the lock: the rows idle MOY_HTTPC_IDLE_MS (every row with `all`)
// taken out into `out`, their count; the reaper armed for the next to expire.
static int pool_expire(int all, void **out) {
    int n = 0;
    uint32_t now = moy_net_ms(), next = 0;
    for (int i = 0; s_kept != NULL && i < MOY_HTTPC_POOL; i++) {
        kept_t *k = &s_kept[i];
        if (k->conn == NULL) {
            continue;
        }
        uint32_t idle = now - k->at;
        if (all || idle >= MOY_HTTPC_IDLE_MS) {
            out[n++] = k->conn;
            k->conn = NULL;
        } else if (next == 0 || MOY_HTTPC_IDLE_MS - idle < next) {
            next = MOY_HTTPC_IDLE_MS - idle;
        }
    }
    if (next != 0) {
        moy_net_reap_after(next);
    }
    return n;
}

static void pool_close(void **conns, int n) {
    for (int i = 0; i < n; i++) {
        moy_conn_close(conns[i]);
    }
}

static void pool_drop(int all) {
    void *gone[MOY_HTTPC_POOL + 1];
    pool_lock();
    int n = pool_expire(all, gone);
    pool_unlock();
    pool_close(gone, n);
}

void moy_httpc_pool_reap(void) {
    pool_drop(0);
}

void moy_httpc_pool_flush(void) {
    pool_drop(1);
}

uint32_t moy_httpc_pool_count(void) {
    uint32_t n = 0;
    pool_lock();
    for (int i = 0; s_kept != NULL && i < MOY_HTTPC_POOL; i++) {
        n += s_kept[i].conn != NULL;
    }
    pool_unlock();
    return n;
}

// A kept connection to (mode, host, port) taken out of the pool, the newest
// such, or NULL. The expired ones, and a taken one no longer alive, are closed.
static void *pool_take(int mode, const char *host, uint16_t port) {
    for (;;) {
        void *gone[MOY_HTTPC_POOL + 1], *conn = NULL;
        pool_lock();
        int n = pool_expire(0, gone);
        int at = -1;
        for (int i = 0; s_kept != NULL && i < MOY_HTTPC_POOL; i++) {
            kept_t *k = &s_kept[i];
            if (k->conn != NULL && k->mode == mode && k->port == port
                && strcmp(k->host, host) == 0
                && (at < 0 || k->seq - s_kept[at].seq < 0x80000000u)) {
                at = i;
            }
        }
        if (at >= 0) {
            conn = s_kept[at].conn;
            s_kept[at].conn = NULL;
        }
        pool_unlock();
        pool_close(gone, n);
        if (conn == NULL || moy_conn_alive(conn)) {
            return conn;
        }
        moy_conn_close(conn);
    }
}

// `c`'s connection kept for the next request, the oldest row closed for it
// when the pool is full; closed instead where the pool keeps none.
static void pool_give(client_t *c) {
    void *gone[MOY_HTTPC_POOL + 2];
    pool_lock();
    int n = pool_expire(0, gone);
    int at = -1;
    for (int i = 0; s_kept != NULL && i < MOY_HTTPC_POOL; i++) {
        if (s_kept[i].conn == NULL) {
            at = i;
            break;
        }
        if (at < 0 || s_kept[i].seq - s_kept[at].seq >= 0x80000000u) {
            at = i;                     // the oldest so far
        }
    }
    if (at < 0) {
        gone[n++] = c->conn;
    } else {
        kept_t *k = &s_kept[at];
        if (k->conn != NULL) {
            gone[n++] = k->conn;
        }
        k->conn = c->conn;
        k->at = moy_net_ms();
        k->seq = ++s_kept_seq;
        k->mode = c->mode;
        k->port = c->port;
        memcpy(k->host, c->host, sizeof(k->host));
        void *none[MOY_HTTPC_POOL + 1];
        pool_expire(0, none);           // arms the reaper for the row just kept
    }
    pool_unlock();
    pool_close(gone, n);
    c->conn = NULL;
}

// The connection `c` is done with: kept when its response's body was read to
// its end, closed otherwise.
static void conn_end(client_t *c) {
    if (c->conn != NULL) {
        if (c->keep && c->left == 0 && c->rest_n == 0) {
            pool_give(c);
        } else {
            moy_conn_close(c->conn);
        }
        c->conn = NULL;
    }
    c->keep = 0;
}

static int handle_of(int i) {
    return (int)s_cl[i].gen << 8 | (i + 1);
}

static client_t *client_at(int h) {
    int i = (h & 0xff) - 1;
    if (s_cl == NULL || h <= 0 || i < 0 || i >= MOY_HTTPC_SLOTS || !s_cl[i].open
        || s_cl[i].gen != (uint16_t)(h >> 8)) {
        return NULL;
    }
    return &s_cl[i];
}

static void client_drop(client_t *c) {
    conn_end(c);
    if (c->head != NULL) {
        moy_net_free(c->head);
        c->head = NULL;
    }
    c->open = 0;
    c->gen = (uint16_t)((c->gen + 1u) & 0x7fffu);
}

// c->head made at least `need` bytes, doubling, its bytes kept: 0, -EIO past
// MOY_HTTPC_HEAD_MAX, or -ENOMEM.
static int head_room(client_t *c, size_t need) {
    if (need <= c->cap) {
        return 0;
    }
    if (need > MOY_HTTPC_HEAD_MAX) {
        return -EIO_;
    }
    size_t cap = c->cap;
    while (cap < need) {
        cap *= 2;
    }
    if (cap > MOY_HTTPC_HEAD_MAX) {
        cap = MOY_HTTPC_HEAD_MAX;
    }
    char *b = moy_net_alloc(cap);
    if (b == NULL) {
        return -ENOMEM_;
    }
    memcpy(b, c->head, c->cap);
    moy_net_free(c->head);
    c->head = b;
    c->cap = cap;
    return 0;
}

// c->head back to MOY_HTTPC_HEAD_FIRST once nothing in it is needed: 0, or
// -ENOMEM.
static int head_shrink(client_t *c) {
    if (c->cap <= MOY_HTTPC_HEAD_FIRST) {
        return 0;
    }
    memset(c->head, 0, c->cap);         // the body's start may be a secret's
    moy_net_free(c->head);
    c->head = moy_net_alloc(MOY_HTTPC_HEAD_FIRST);
    c->cap = c->head != NULL ? MOY_HTTPC_HEAD_FIRST : 0;
    return c->head != NULL ? 0 : -ENOMEM_;
}

size_t moy_httpc_head_room(int h) {
    client_t *c = client_at(h);
    return c != NULL ? c->cap : 0;
}

// The request sent on c->conn and its response's head read into c->head: 0,
// or -errno; `*n` the bytes that came either way.
static int ask(client_t *c, const char *path, const char *agent, uint32_t flags,
               const char *range, const moy_httpc_req_t *q, moy_http_resp_t *r, size_t *n) {
    *n = 0;
    int k;
    // A stream of no stated length ends with its connection, which a server
    // asked to keep it may leave open (aiohttp, Home Assistant's, does).
    int keep = MOY_HTTPC_POOL > 0 && !(flags & MOY_HTTPC_MEDIA);
    char len[40] = "";
    if (q != NULL && (q->body_n > 0 || strcmp(q->method, "GET") != 0)) {
        snprintf(len, sizeof(len), "Content-Length: %lu\r\n", (unsigned long)q->body_n);
    }
    for (;;) {
        k = snprintf(c->head, c->cap,
                     "%s %s HTTP/1.0\r\nHost: %s%s\r\nUser-Agent: %s\r\n%s%sConnection: %s\r\n%s%.*s%s\r\n",
                     q != NULL ? q->method : "GET", path, c->host, c->named,
                     agent, (flags & MOY_HTTPC_ICY) ? "Icy-MetaData: 1\r\n" : "",
                     range, keep ? "keep-alive" : "close", len,
                     q != NULL ? (int)q->head_n : 0, q != NULL ? q->head : "",
                     q != NULL && q->more != NULL ? q->more : "");
        if (k <= 0 || k >= MOY_HTTPC_HEAD_MAX) {
            return -EINVAL_;
        }
        if ((size_t)k < c->cap) {
            break;
        }
        int rc = head_room(c, (size_t)k + 1u);
        if (rc != 0) {
            return rc;
        }
    }
    int rc = moy_conn_write(c->conn, c->head, (size_t)k);
    if (q != NULL) {
        memset(c->head, 0, (size_t)k);  // a caller's header may be a credential
        if (rc == 0 && q->body_n > 0) {
            rc = moy_conn_write(c->conn, q->body, q->body_n);
        }
    }
    if (rc != 0) {
        return rc;
    }
    for (;;) {
        if (*n >= c->cap) {
            rc = head_room(c, *n + 1u);
            if (rc != 0) {
                return rc;
            }
        }
        int got = moy_conn_read(c->conn, c->head + *n, c->cap - *n);
        if (got < 0) {
            return got;
        }
        if (got == 0) {
            return -EIO_;
        }
        *n += (size_t)got;
        if (moy_http_resp_parse(c->head, *n, r) == MOY_HTTP_OK) {
            return 0;
        }
    }
}

// `n` bytes of a transfer-coded body, which its reader gets as they came,
// followed through their chunks to the last one's end (CH_LAST).
static void chunks_pass(client_t *c, const char *p, size_t n) {
    for (const char *end = p + n; p < end; p++) {
        int x = *p >= '0' && *p <= '9' ? *p - '0'
                : (*p | 32) >= 'a' && (*p | 32) <= 'f' ? (*p | 32) - 'a' + 10 : -1;
        if (c->part == CH_DATA) {
            size_t k = (size_t)(end - p) < c->left ? (size_t)(end - p) : c->left;
            c->left -= (uint32_t)k;
            p += k - 1u;
            c->part = c->left > 0 ? CH_DATA : CH_GAP;
        } else if (c->part == CH_SIZE && x >= 0) {
            c->left = c->left >> 28 ? 0xffffffffu : c->left << 4 | (uint32_t)x;
        } else if (c->part == CH_SIZE || c->part == CH_EXT) {
            c->part = *p != '\n' ? CH_EXT : c->left > 0 ? CH_DATA : CH_TRAIL;
        } else if (c->part == CH_GAP) {
            c->part = *p == '\n' ? CH_SIZE : CH_GAP;
        } else if (c->part != CH_LAST && *p != '\r') {
            c->part = *p != '\n' ? CH_LINE : c->part == CH_LINE ? CH_TRAIL : CH_LAST;
        }
    }
}

// One GET, or `q`: a connection, a kept one where the pool has it, with its head
// read into c->head. 0, or -errno.
static int get_once(client_t *c, const char *url, const char *agent, uint32_t flags,
                    const char *range, const moy_httpc_req_t *q, moy_http_resp_t *r) {
    char host[MOY_URL_HOST_MAX];
    int tls;
    uint16_t port;
    const char *path;
    if (moy_url_parse(url, &tls, host, sizeof(host), &port, &path) != 0) {
        return -EINVAL_;
    }
    int mode = !tls ? MOY_CONN_PLAIN : (flags & MOY_HTTPC_SIGNED) ? MOY_CONN_TLS_SIGNED
               : MOY_CONN_TLS;
    if (mode == MOY_CONN_TLS && !moy_conn_verifies()) {
        return -MOY_HTTPC_ETLS;
    }
    c->keep = c->sized = c->part = 0;
    c->mode = (uint8_t)mode;
    c->port = port;
    memcpy(c->host, host, sizeof(c->host));
    c->named[0] = '\0';
    if (port != (tls ? 443 : 80)) {
        snprintf(c->named, sizeof(c->named), ":%u", (unsigned)port);
    }
    size_t n;
    for (int fresh = q != NULL && strcmp(q->method, "GET") != 0;; fresh = 1) {
        c->conn = fresh ? NULL : pool_take(mode, host, port);
        int kept = c->conn != NULL;
        if (!kept) {
            int rc = moy_conn_open(host, port, mode, &c->conn);
            if (rc != 0) {
                c->conn = NULL;
                return rc;
            }
        }
        // An address a house, a list or a redirect gave, seen on the
        // connection: a name says nothing of where it leads.
        if ((flags & (MOY_HTTPC_MEDIA | MOY_HTTPC_WORKER)) && moy_conn_mine(c->conn)) {
            moy_conn_close(c->conn);
            c->conn = NULL;
            return -EACCES_;
        }
        int rc = ask(c, path, agent, flags, range, q, r, &n);
        if (rc == 0) {
            break;
        }
        if (!kept || n != 0) {
            return rc;
        }
        moy_conn_close(c->conn);        // the server closed it meanwhile: once more, fresh
        c->conn = NULL;
    }
    c->head_n = r->head_end;
    c->rest = r->head_end;
    c->rest_n = n - r->head_end;
    c->sized = r->sized && !r->coded && c->rest_n <= r->clen;
    c->keep = r->keep && c->sized;
    c->left = c->sized ? r->clen - (uint32_t)c->rest_n : 0u;
    if (r->coded && !(flags & MOY_HTTPC_MEDIA)) {
        c->part = CH_SIZE;
        chunks_pass(c, c->head + c->rest, c->rest_n);
    }
    return 0;
}

int moy_httpc_init(void) {
    if (s_cl == NULL) {
        size_t n = sizeof(client_t) * MOY_HTTPC_SLOTS + sizeof(kept_t) * MOY_HTTPC_POOL;
        client_t *cl = moy_net_alloc(n);
        if (cl == NULL) {
            return -ENOMEM_;
        }
        memset(cl, 0, n);
        s_kept = MOY_HTTPC_POOL > 0 ? (kept_t *)(void *)(cl + MOY_HTTPC_SLOTS) : NULL;
        s_cl = cl;
    }
    return 0;
}

int moy_httpc_open(const char *url, const char *agent, int *status,
                   uint32_t *clen) {
    return moy_httpc_open_ex(url, agent, 0, status, clen);
}

static int open_with(const char *url, const char *agent, uint32_t flags, const char *range,
                     const moy_httpc_req_t *q, int *status, uint32_t *clen);

int moy_httpc_open_ex(const char *url, const char *agent, uint32_t flags, int *status,
                      uint32_t *clen) {
    return open_with(url, agent, flags, "", NULL, status, clen);
}

int moy_httpc_open_range(const char *url, const char *agent, uint32_t start, uint32_t n,
                         int *status, uint32_t *clen) {
    char range[48];
    if (n == 0 || (uint64_t)start + n - 1u > 0xffffffffu) {
        return -EINVAL_;
    }
    snprintf(range, sizeof(range), "Range: bytes=%lu-%lu\r\n", (unsigned long)start,
             (unsigned long)(start + n - 1u));
    return open_with(url, agent, 0, range, NULL, status, clen);
}

int moy_httpc_open_from(const char *url, const char *agent, uint32_t flags, uint32_t start,
                        int *status, uint32_t *clen) {
    return moy_httpc_open_with(url, agent, flags, start, NULL, status, clen);
}

int moy_httpc_open_with(const char *url, const char *agent, uint32_t flags, uint32_t start,
                        const char *more, int *status, uint32_t *clen) {
    char range[32] = "";
    moy_httpc_req_t q = { .method = "GET", .head = "", .more = more };
    if (start > 0) {
        snprintf(range, sizeof(range), "Range: bytes=%lu-\r\n", (unsigned long)start);
    }
    return open_with(url, agent, flags, range, more != NULL ? &q : NULL, status, clen);
}

// A redirect's connection done with, the Location copied out of its head:
// its body read and dropped when the connection is kept and the body short,
// so the next hop can take it.
static void hop_end(client_t *c) {
    c->rest_n = 0;
    if (c->left > MOY_HTTPC_HOP_BODY) {
        c->keep = 0;
    }
    while (c->keep && c->left > 0) {
        int k = moy_conn_read(c->conn, c->head, c->left < c->cap ? c->left : c->cap);
        if (k <= 0 || (uint32_t)k > c->left) {
            c->keep = 0;
            break;
        }
        c->left -= (uint32_t)k;
    }
    conn_end(c);
}

// A free client of `flags`' caller, its head buffer made, into `*at`: 0, or
// -errno.
static int client_take(uint32_t flags, int *at) {
    if (moy_httpc_init() != 0) {
        return -ENOMEM_;
    }
    int i = (flags & MOY_HTTPC_MEDIA) ? VM_SLOTS + 1 : (flags & MOY_HTTPC_WORKER) ? VM_SLOTS : 0;
    int end = (flags & MOY_HTTPC_MEDIA) ? MOY_HTTPC_SLOTS : (flags & MOY_HTTPC_WORKER) ? VM_SLOTS + 1 : VM_SLOTS;
    char *head = moy_net_alloc(MOY_HTTPC_HEAD_FIRST);
    if (head == NULL) {
        return -ENOMEM_;
    }
    // The VM's two are taken on the fetch worker's task too (GOING ON).
    pool_lock();
    while (i < end && s_cl[i].open) {
        i++;
    }
    if (i < end) {
        s_cl[i].open = 1;
    }
    pool_unlock();
    if (i == end) {
        moy_net_free(head);
        return -EBADF_;
    }
    client_t *c = &s_cl[i];
    c->head = head;
    c->cap = MOY_HTTPC_HEAD_FIRST;
    *at = i;
    return 0;
}

static int open_with(const char *url, const char *agent, uint32_t flags, const char *range,
                     const moy_httpc_req_t *q, int *status, uint32_t *clen) {
    size_t ul = strlen(url);
    if (ul >= URL_MAX) {
        return -EINVAL_;
    }
    int i, rc = client_take(flags, &i);
    if (rc != 0) {
        return rc;
    }
    client_t *c = &s_cl[i];
    char *cur = moy_net_alloc(ul + 1u);
    if (cur == NULL) {
        client_drop(c);
        return -ENOMEM_;
    }
    memcpy(cur, url, ul + 1u);
    for (int hop = 0;; hop++) {
        moy_http_resp_t r;
        rc = get_once(c, cur, agent, flags, range, q, &r);
        if (rc != 0) {
            break;
        }
        int redirect = r.status == 301 || r.status == 302 || r.status == 303
                       || r.status == 307 || r.status == 308;
        if (!redirect || q != NULL || r.loc == NULL || r.loc_n == 0 || hop >= MOY_HTTPC_HOPS) {
            *status = r.status;
            *clen = r.clen;
            break;
        }
        size_t nn = r.loc_n + 1u + (r.loc[0] == '/' ? strlen(c->host) + 16u : 0u);
        if (nn > URL_MAX) {
            nn = URL_MAX;
        }
        char *next = moy_net_alloc(nn);
        if (next == NULL) {
            rc = -ENOMEM_;
            break;
        }
        if (r.loc[0] == '/') {
            char host[MOY_URL_HOST_MAX];
            int tls;
            uint16_t port;
            const char *path;
            moy_url_parse(cur, &tls, host, sizeof(host), &port, &path);
            int dflt = (tls && port == 443) || (!tls && port == 80);
            char pp[8] = "";
            if (!dflt) {
                snprintf(pp, sizeof(pp), ":%u", (unsigned)port);
            }
            snprintf(next, nn, "%s://%s%s%.*s", tls ? "https" : "http", host, pp,
                     (int)r.loc_n, r.loc);
        } else {
            snprintf(next, nn, "%.*s", (int)r.loc_n, r.loc);
        }
        moy_net_free(cur);
        cur = next;
        hop_end(c);
        rc = head_shrink(c);
        if (rc != 0) {
            break;
        }
    }
    moy_net_free(cur);
    if (rc != 0) {
        client_drop(c);
        return rc;
    }
    return handle_of(i);
}

// A body read off the connection into `p`, and where its end is judged: one
// that ends short of its length, or before its last chunk, is -EIO, however
// often it is asked, and its connection is not kept. Without either the
// connection's end is the body's.
static int body_read(client_t *c, const void *p, int k) {
    if (k > 0 && c->part != CH_NONE) {
        chunks_pass(c, p, (size_t)k);
    } else if (k > 0 && c->sized) {
        c->left -= (uint32_t)k;
    } else if (k <= 0) {
        c->keep = 0;
        if (k == 0 && (c->sized || (c->part != CH_NONE && c->part != CH_LAST))) {
            return -EIO_;
        }
    }
    return k;
}

int moy_httpc_read(int h, void *buf, size_t n) {
    client_t *c = client_at(h);
    if (c == NULL) {
        return -EBADF_;
    }
    if (n == 0) {
        return 0;
    }
    if (c->rest_n > 0) {
        size_t k = c->rest_n < n ? c->rest_n : n;
        memcpy(buf, c->head + c->rest, k);
        c->rest += k;
        c->rest_n -= k;
        return (int)k;
    }
    if (c->sized && n > c->left) {
        n = c->left;
        if (n == 0) {
            return 0;                   // the body's end; the connection stays for the pool
        }
    }
    if (n > 0x7fffffffu) {
        n = 0x7fffffffu;
    }
    return body_read(c, buf, moy_conn_read(c->conn, buf, n));
}

int moy_httpc_read_wait(int h, void *buf, size_t n, uint32_t ms) {
    client_t *c = client_at(h);
    if (c == NULL) {
        return -EBADF_;
    }
    if (c->rest_n > 0 || n == 0 || (c->sized && c->left == 0)) {
        return moy_httpc_read(h, buf, n);
    }
    if (c->sized && n > c->left) {
        n = c->left;
    }
    if (n > 0x7fffffffu) {
        n = 0x7fffffffu;
    }
    int k = moy_conn_read_wait(c->conn, buf, n, ms);
    return k == -MOY_HTTPC_EAGAIN ? k : body_read(c, buf, k);
}

int moy_httpc_read_now(int h, void *buf, size_t n) {
    client_t *c = client_at(h);
    if (c == NULL) {
        return -EBADF_;
    }
    if (c->rest_n > 0 || n == 0 || (c->sized && c->left == 0)) {
        return moy_httpc_read(h, buf, n);
    }
    if (c->sized && n > c->left) {
        n = c->left;
    }
    int k = moy_conn_read_now(c->conn, buf, n < 0x7fffffffu ? n : 0x7fffffffu);
    return k == -MOY_HTTPC_EAGAIN ? k : body_read(c, buf, k);
}

int moy_httpc_header(int h, const char *name, char *out, size_t cap) {
    client_t *c = client_at(h);
    if (c == NULL || cap == 0) {
        return -1;
    }
    size_t nl = strlen(name);
    const char *p = c->head, *end = c->head + c->head_n;
    while (p < end) {
        const char *eol = memchr(p, '\n', (size_t)(end - p));
        if (eol == NULL) {
            eol = end;
        }
        const char *colon = memchr(p, ':', (size_t)(eol - p));
        if (colon != NULL && (size_t)(colon - p) == nl && name_is(p, nl, name)) {
            const char *v = colon + 1, *ve = eol;
            while (v < ve && is_ws(*v)) {
                v++;
            }
            while (ve > v && (is_ws(ve[-1]) || ve[-1] == '\r')) {
                ve--;
            }
            size_t k = (size_t)(ve - v) < cap - 1 ? (size_t)(ve - v) : cap - 1;
            memcpy(out, v, k);
            out[k] = '\0';
            return (int)k;
        }
        p = eol + 1;
    }
    return -1;
}

void moy_httpc_etag(int h, char out[MOY_HTTPC_ETAG]) {
    char v[MOY_HTTPC_ETAG];
    int n = moy_httpc_header(h, "etag", v, sizeof(v));
    out[0] = '\0';
    if (n > 0 && n < MOY_HTTPC_ETAG - 1) {
        snprintf(out, MOY_HTTPC_ETAG, "%s", strncmp(v, "W/", 2) == 0 ? v + 2 : v);
    }
}

static int all_digits(const char **p, uint32_t *v) {
    uint64_t x = 0;
    const char *s = *p;
    while (**p >= '0' && **p <= '9' && x <= 0xffffffffu) {
        x = x * 10u + (uint32_t)(*(*p)++ - '0');
    }
    *v = (uint32_t)x;
    return *p > s && x <= 0xffffffffu;
}

int moy_httpc_rest_of(int h, uint32_t from, uint32_t file) {
    char v[64];
    const char *p = v;
    uint32_t a, b, n;
    return moy_httpc_header(h, "content-range", v, sizeof(v)) > 0
           && strncmp(p, "bytes ", 6) == 0 && (p += 6, all_digits(&p, &a)) && *p++ == '-'
           && all_digits(&p, &b) && *p++ == '/' && all_digits(&p, &n) && *p == '\0'
           && a == from && n == file && b == n - 1u;
}

void moy_httpc_close(int h) {
    client_t *c = client_at(h);
    if (c != NULL) {
        client_drop(c);
    }
}

int moy_httpc_get(const char *url, const char *agent, size_t cap, int *status,
                  char **body, size_t *n) {
    return moy_httpc_get_ex(url, agent, 0, cap, status, body, n);
}

int moy_httpc_get_ex(const char *url, const char *agent, uint32_t flags, size_t cap,
                     int *status, char **body, size_t *n) {
    uint32_t clen = 0;
    *body = NULL;
    *n = 0;
    int h = moy_httpc_open_ex(url, agent, flags, status, &clen);
    if (h < 0) {
        return h;
    }
    size_t want = clen && clen < cap ? clen : cap, got = 0;
    char *b = moy_net_alloc_body(want + 1u);
    if (b == NULL) {
        moy_httpc_close(h);
        return -ENOMEM_;
    }
    int rc = 0;
    if (*status == 200) {
        while (got < want) {
            int k = moy_httpc_read(h, b + got, want - got);
            if (k < 0) {
                rc = k;
                break;
            }
            if (k == 0) {
                break;
            }
            got += (size_t)k;
        }
    }
    moy_httpc_close(h);
    if (rc != 0) {
        moy_net_free(b);
        return rc;
    }
    b[got] = '\0';
    *body = b;
    *n = got;
    return 0;
}

// What of a request's reply is its body, into `b` (room for cap + 1): 0 with
// `*n`, or -errno.
static int reply_read(int h, const moy_http_resp_t *r, char *b, size_t cap, size_t *n) {
    if (r->status == 204 || r->status == 304) {
        return 0;                       // neither has a body, whatever its head says
    }
    if (r->coded) {
        return -EIO_;                   // to an HTTP/1.0 request no server may
    }
    if (r->sized && r->clen > cap) {
        return -MOY_HTTPC_ENOSPC;
    }
    size_t want = r->sized ? r->clen : cap + 1u;    // one past the cap tells of more
    while (*n < want) {
        int k = moy_httpc_read(h, b + *n, want - *n);
        if (k <= 0) {
            return k;
        }
        *n += (size_t)k;
    }
    return *n > cap ? -MOY_HTTPC_ENOSPC : 0;
}

int moy_httpc_request(const char *url, const char *agent, uint32_t flags,
                      const moy_httpc_req_t *q, size_t cap, int *status, char **body,
                      size_t *n) {
    *body = NULL;
    *n = 0;
    int i, rc = client_take(flags, &i);
    if (rc != 0) {
        return rc;
    }
    client_t *c = &s_cl[i];
    moy_http_resp_t r;
    rc = get_once(c, url, agent, flags, "", q, &r);
    char *b = NULL;
    size_t got = 0, room = 0;
    if (rc == 0) {
        room = r.sized && r.clen < cap ? r.clen : cap;
        b = moy_net_alloc_body(room + 2u);
        rc = b == NULL ? -ENOMEM_ : reply_read(handle_of(i), &r, b, cap, &got);
    }
    if (q->wipe && c->head != NULL) {
        memset(c->head, 0, c->cap);     // the body's start came with the head
    }
    client_drop(c);
    if (rc != 0) {
        if (q->wipe && b != NULL) {
            memset(b, 0, room);
        }
        moy_net_free(b);
        return rc;
    }
    b[got] = '\0';
    *status = r.status;
    *body = b;
    *n = got;
    return 0;
}

// -- the updater -----------------------------------------------------------------------------------

#define DL_BUF 16384
#define AGENT "moybyte-ota"
#define MOY_OTA_PATH_MAX 96
#define MOY_OTA_NAP_MS 20           // a step's turn while a try waits or runs
#define MOY_OTA_POLL_MS 5           // ...and between two looks at a quiet connection
#define TOO_WEAK "The connection is too weak. Try again later."

// The fetch worker, which opens a download again: weak, for an image without
// it (the installer, a fuzzer), whose try is made by the step.
#pragma weak moy_fetch_job
#pragma weak moy_fetch_run

// The file sink's volumes are the store's (moy_vol.h), taken weak: a build
// without the store (the installer, a fuzzer) has no file sink.
#if FILE_SINK
#pragma weak moy_vol_at
#pragma weak moy_vol_open
#pragma weak moy_vol_write
#pragma weak moy_vol_close
#pragma weak moy_vol_remove
#endif

// One try to open the download again (moy_ota.h, GOING ON), made by the VM and
// run on the fetch worker. Whichever of the two comes last to `state` frees it.
typedef struct {
    uint8_t state;                  // TRY_*
    char *url;
    uint32_t from;
    int h, status;
    uint32_t clen;
} try_t;
enum { TRY_RUNS, TRY_DONE, TRY_DROPPED };

typedef struct {
    moy_ota_state_t st;
    int h;                          // the download's client handle, 0 when none
    char *url;                      // the image's, while its download is open
    char etag[MOY_HTTPC_ETAG];            // its first answer's, "" for none
    uint32_t whole;                 // the served file's length, 0 where it was not said
    uint32_t have;                  // bytes in `buf` that wait for the sink
    uint32_t skip;                  // bytes of a whole file to read past
    uint32_t came;                  // moy_net_ms of the connection's last bytes, or its opening
    uint32_t fresh;                 // ...of the download's last new byte
    uint32_t due;                   // ...of its next try
    uint8_t tries, repeats;         // since the last new byte: tries, answers of 200
    try_t *again;                   // the try under way
    uint8_t *hold;                  // the installer's image, whole before its partition is touched
    uint32_t put;                   // ...of it, the bytes written since; 0 until it is judged
    moy_sha256_t sha;
    uint8_t want[32];
    uint8_t check_sha;
    uint8_t first;                  // the sink has had no byte yet
    char *buf;                      // DL_BUF, the step's bytes, held while a download is open
    uint8_t *carry;                 // the C6 sink's partial chunk
    uint32_t carry_n;
    void *file;                     // the file sink's open file (moy_vol_file_t)
    char path[MOY_OTA_PATH_MAX];    // and its path
    char speaks[MOY_INSTALLER_SPEAKS_MAX];  // the installer sink's version string
} ota_t;

// The updater's state is kernel memory, made by moy_ota_reserve at the
// station's first start (or at its first use where nothing reserved it);
// every entry answers a failure when it cannot be made.
static ota_t *s_up;
#define s_u (*s_up)

static int ota_ready(void) {
    if (s_up == NULL) {
        s_up = moy_net_alloc(sizeof(ota_t));
    }
    return s_up != NULL;
}

void moy_ota_reserve(void) {
    moy_httpc_init();
    (void)ota_ready();
}

int moy_ota_busy(void) {
    return s_up != NULL && s_u.st.phase != MOY_OTA_IDLE && s_u.st.phase != MOY_OTA_FAILED;
}

void moy_ota_state(moy_ota_state_t *out) {
    if (!ota_ready()) {
        memset(out, 0, sizeof(*out));
        snprintf(out->err, sizeof(out->err), "no memory");
        return;
    }
    *out = s_u.st;
}

const char *moy_ota_error(void) {
    return ota_ready() ? s_u.st.err : "no memory";
}

static int fail(const char *fmt, ...) __attribute__((format(printf, 1, 2)));

static int fail(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(s_u.st.err, sizeof(s_u.st.err), fmt, ap);
    va_end(ap);
    return -1;
}

// What the screen says when the sink refuses a write: no room, or no write.
static int sink_fail(int rc) {
    return fail("%s", rc == -28 ? "Not enough room for it." : "Couldn't save the update.");
}

static int c6_present(void) {
    return moy_c6_ota_begin != NULL && moy_c6_ota_write != NULL
           && moy_c6_ota_end != NULL && moy_c6_ota_activate != NULL;
}

// The file sink's file closed, and removed unless it is whole and verified.
static int file_close(int keep) {
    #if FILE_SINK
    int rc = 0;
    if (s_u.file != NULL) {
        rc = moy_vol_close(s_u.file);
        s_u.file = NULL;
    }
    moy_vol_t v;
    const char *rest;
    if ((!keep || rc != 0) && s_u.path[0] != '\0' && moy_vol_at(s_u.path, &v, &rest) == 0) {
        moy_vol_remove(&v, rest);
    }
    s_u.path[0] = '\0';
    return rc;
    #else
    (void)keep;
    return -1;
    #endif
}

static void drop_sink(void) {
    if (s_u.st.sink == MOY_OTA_SINK_SLOT
        && (s_u.st.phase == MOY_OTA_FETCHING || s_u.st.phase == MOY_OTA_WRITING
            || s_u.st.phase == MOY_OTA_VERIFIED)) {
        moy_slot_abort();
    }
    if (s_u.st.sink == MOY_OTA_SINK_FILE && s_u.file != NULL) {
        file_close(0);
    }
    if (s_u.st.sink == MOY_OTA_SINK_INSTALLER && s_u.st.phase == MOY_OTA_FETCHING) {
        moy_inst_abort();
    }
    moy_net_free(s_u.hold);
    s_u.hold = NULL;
    s_u.carry_n = 0;
}

static void try_free(try_t *t) {
    if (t->h > 0) {
        moy_httpc_close(t->h);
    }
    moy_net_free(t->url);
    moy_net_free(t);
}

static void try_run(void *arg) {
    try_t *t = arg;
    int h = moy_httpc_open_from(t->url, AGENT, MOY_HTTPC_SIGNED, t->from, &t->status, &t->clen);
    t->h = h;
    if (__atomic_exchange_n(&t->state, TRY_DONE, __ATOMIC_ACQ_REL) == TRY_DROPPED) {
        try_free(t);
    }
}

static void conn_close(void) {
    if (s_u.h > 0) {
        moy_httpc_close(s_u.h);
        s_u.h = 0;
    }
}

// The download's connection, the try for another and its buffer given back:
// every way out of one ends here. The reads and the sinks are done with the
// buffer when they return.
static void close_stream(void) {
    conn_close();
    try_t *t = s_u.again;
    s_u.again = NULL;
    if (t != NULL && __atomic_exchange_n(&t->state, TRY_DROPPED, __ATOMIC_ACQ_REL) == TRY_DONE) {
        try_free(t);
    }
    moy_net_free(s_u.url);
    s_u.url = NULL;
    s_u.have = 0;
    s_u.st.slow = 0;
    moy_net_free(s_u.buf);
    s_u.buf = NULL;
}

static int dl_failed(void) {
    close_stream();
    drop_sink();
    s_u.st.phase = MOY_OTA_FAILED;
    s_u.st.done = 0;
    return -1;
}

static moy_ota_key_t *s_trust;
static int s_ntrust;

void moy_ota_trust(const moy_ota_key_t *keys, int n) {
    moy_net_free(s_trust);
    s_trust = NULL;
    s_ntrust = 0;
    if (keys != NULL && n > 0) {
        s_trust = moy_net_alloc(sizeof(moy_ota_key_t) * (size_t)n);
        if (s_trust != NULL) {
            memcpy(s_trust, keys, sizeof(moy_ota_key_t) * (size_t)n);
            s_ntrust = n;
        }
    }
}

// Whether the manifest brings an installer this board can write into a
// partition that holds none (THE INSTALLER'S UPDATE): it judges, and it fits.
static int installer_comes(const char *text, size_t n, int require_sig) {
    char why[64];
    const char *te = text + n, *o = moy_json_ws(text, te), *oe = moy_json_value(o, te, 0);
    const char *v, *ve;
    int64_t size = 0;
    return moy_inst_room() != 0
           && moy_ota_judge_installer(text, n, require_sig, s_trust, s_ntrust, why,
                                      sizeof(why)) == MOY_OTA_OK
           && oe != NULL && moy_json_get(o, oe, "installer", &v, &ve)
           && moy_json_kind(v, ve) == MOY_JSON_OBJ && moy_json_get(v, ve, "size", &v, &ve)
           && moy_json_int(v, ve, &size) && size > 0 && size <= (int64_t)moy_inst_room();
}

int moy_ota_check(const char *url, const char *board, int require_sig,
                  char **text, size_t *n) {
    if (!ota_ready()) {
        return MOY_OTA_ERR;
    }
    s_u.st.err[0] = '\0';
    *text = NULL;
    *n = 0;
    int status = 0;
    char *body;
    size_t got;
    int rc = moy_httpc_get_ex(url, AGENT, MOY_HTTPC_SIGNED, MOY_OTA_MANIFEST_MAX, &status,
                              &body, &got);
    if (rc != 0) {
        fail("net error %d", -rc);
        return MOY_OTA_ERR;
    }
    if (status != 200) {
        moy_net_free(body);
        if (status == 404 || status == 410) {
            return MOY_OTA_ABSENT;
        }
        fail("http %d", status);
        return MOY_OTA_ERR;
    }
    if (moy_ota_judge(body, got, board, require_sig, s_trust, s_ntrust, s_u.st.err,
                      sizeof(s_u.st.err)) != MOY_OTA_OK) {
        moy_net_free(body);
        return MOY_OTA_ERR;
    }
    char running[MOY_OTA_LAYOUT_HEX + 1];
    int needs = moy_ota_needs(body, got, moy_ota_layout(running) == 0 ? running : NULL,
                              moy_slot_exists() || moy_installer_speaks() != 0
                              || installer_comes(body, got, require_sig));
    *text = body;
    *n = got;
    return needs;
}

int moy_ota_dl_begin(const char *url, uint32_t size, const char *sha_hex,
                     int sink) {
    if (!ota_ready()) {
        return -1;
    }
    moy_ota_cancel();
    memset(&s_u.st, 0, sizeof(s_u.st));
    s_u.st.sink = (uint8_t)sink;
    if (url == NULL || url[0] == '\0') {
        return fail("manifest has no url");
    }
    if (sink == MOY_OTA_SINK_C6 && !c6_present()) {
        return fail("no c6 updater");
    }
    if (sink != MOY_OTA_SINK_SLOT && sink != MOY_OTA_SINK_C6
        && !(sink == MOY_OTA_SINK_FILE && s_u.path[0] != '\0')
        && !(sink == MOY_OTA_SINK_INSTALLER && s_u.speaks[0] != '\0')) {
        return fail("bad sink");
    }
    size_t sn = sha_hex != NULL ? strlen(sha_hex) : 0;
    s_u.check_sha = sn > 0;
    if (sn > 0 && !moy_hex_decode(sha_hex, sn, s_u.want, 32)) {
        return fail("bad sha256");
    }
    s_u.buf = moy_net_alloc(DL_BUF);
    if (s_u.buf == NULL) {
        return fail("no memory");
    }
    int status = 0;
    uint32_t clen = 0;
    int h = moy_httpc_open_ex(url, AGENT, MOY_HTTPC_SIGNED, &status, &clen);
    if (h < 0) {
        close_stream();
        return fail("net error %d", -h);
    }
    s_u.h = h;
    if (status != 200) {
        close_stream();
        return fail("http %d", status);
    }
    size_t un = strlen(url) + 1u;
    s_u.url = moy_net_alloc(un);
    if (s_u.url == NULL) {
        close_stream();
        return fail("no memory");
    }
    memcpy(s_u.url, url, un);
    moy_httpc_etag(h, s_u.etag);
    s_u.whole = clen;
    s_u.have = s_u.skip = 0;
    s_u.tries = s_u.repeats = 0;
    s_u.came = s_u.fresh = moy_net_ms();
    s_u.st.dl_total = size ? size : clen;
    s_u.st.total = s_u.st.dl_total;
    if (sink == MOY_OTA_SINK_SLOT || sink == MOY_OTA_SINK_INSTALLER) {
        uint32_t cap = 0;
        int inst = sink == MOY_OTA_SINK_INSTALLER, rc = 0;
        s_u.put = 0;
        if (inst && s_u.check_sha && s_u.st.dl_total != 0
            && s_u.st.dl_total <= moy_inst_room()) {
            s_u.hold = moy_inst_hold(s_u.st.dl_total);
        }
        if (s_u.hold != NULL) {
            cap = moy_inst_room();
        } else {
            rc = inst ? moy_inst_open(s_u.st.dl_total, &cap)
                      : moy_slot_open(s_u.st.dl_total, &cap);
        }
        if (rc == -27 || (rc == 0 && s_u.st.dl_total > cap)) {
            if (rc == 0) {
                if (inst) {
                    moy_inst_abort();
                } else {
                    moy_slot_abort();
                }
            }
            close_stream();
            return fail("image %uK > slot %uK", (unsigned)(s_u.st.dl_total / 1024u),
                        (unsigned)(cap / 1024u));
        }
        if (rc != 0) {
            close_stream();
            return rc == -19 ? fail("no installer partition") : sink_fail(rc);
        }
    } else if (sink == MOY_OTA_SINK_FILE) {
        #if FILE_SINK
        moy_vol_t v;
        const char *rest;
        moy_vol_file_t *f = NULL;
        int rc = moy_vol_at(s_u.path, &v, &rest);
        if (rc == 0) {
            rc = moy_vol_open(&v, rest, MOY_VOL_WRITE | MOY_VOL_HELD, &f);
        }
        s_u.file = f;
        #else
        int rc = 19;
        #endif
        if (rc != 0) {
            s_u.file = NULL;
            close_stream();
            return sink_fail(-rc);
        }
    } else {
        if (s_u.carry == NULL) {
            s_u.carry = moy_net_alloc(MOY_OTA_C6_CHUNK);
        }
        if (s_u.carry == NULL) {
            close_stream();
            return fail("no memory");
        }
        if (moy_c6_ota_begin() != 0) {
            close_stream();
            return fail("c6 ota_begin refused");
        }
        s_u.carry_n = 0;
    }
    moy_sha256_init(&s_u.sha);
    s_u.first = 1;
    s_u.st.phase = MOY_OTA_FETCHING;
    return 0;
}

// The C6 sink in whole chunks: `flush` writes the partial one too.
static int c6_put(const uint8_t *p, size_t n, int flush) {
    while (n > 0 || (flush && s_u.carry_n > 0)) {
        size_t take = MOY_OTA_C6_CHUNK - s_u.carry_n;
        if (take > n) {
            take = n;
        }
        memcpy(s_u.carry + s_u.carry_n, p, take);
        s_u.carry_n += (uint32_t)take;
        p += take;
        n -= take;
        if (s_u.carry_n == MOY_OTA_C6_CHUNK || (flush && n == 0)) {
            if (moy_c6_ota_write(s_u.carry, s_u.carry_n) != 0) {
                return -1;
            }
            s_u.carry_n = 0;
        }
    }
    return 0;
}

static int sink_put(const uint8_t *p, size_t n) {
    if (s_u.st.sink == MOY_OTA_SINK_C6) {
        if (c6_put(p, n, 0) != 0) {
            return fail("c6 write refused");
        }
    } else if (s_u.st.sink == MOY_OTA_SINK_FILE) {
        if (s_u.first && n > 0 && p[0] != 0xE9) {
            return fail("not an app image");
        }
        #if FILE_SINK
        int rc = moy_vol_write(s_u.file, p, n);
        #else
        int rc = 19;
        #endif
        if (rc != 0) {
            return sink_fail(-rc);
        }
    } else {
        if (s_u.first && n > 0 && p[0] != 0xE9) {
            return fail("not an app image");
        }
        int rc = 0;
        if (s_u.hold != NULL) {
            memcpy(s_u.hold + s_u.st.dl_done, p, n);
        } else {
            rc = s_u.st.sink == MOY_OTA_SINK_INSTALLER ? moy_inst_write(p, n)
                                                       : moy_slot_write(p, n);
        }
        if (rc != 0) {
            return sink_fail(rc);
        }
    }
    if (n > 0) {
        s_u.first = 0;
    }
    s_u.st.done += (uint32_t)n;
    return 0;
}

// -- GOING ON (moy_ota.h) --

static int can_go_on(void) {
    return s_u.st.dl_total != 0 && (s_u.check_sha || s_u.etag[0] != '\0');
}

// The connection is no good: closed, and the next try's time set.
static void lost(void) {
    conn_close();
    s_u.st.slow = 1;
    uint32_t wait = 0;
    if (s_u.tries > 0) {
        wait = s_u.tries > 5 ? MOY_OTA_WAIT_MS : 1000u << (s_u.tries - 1u);
        wait = wait < MOY_OTA_WAIT_MS ? wait : MOY_OTA_WAIT_MS;
    }
    s_u.due = moy_net_ms() + wait;
}

// The answer to a try from byte `from`, taken: 1 for one the download goes on
// from, 0 for one worth another try, -1 with the reason.
static int take_answer(int h, int status, uint32_t clen, uint32_t from) {
    if (h <= 0 || status == 408 || status == 429 || status >= 500) {
        if (h > 0) {
            moy_httpc_close(h);
        }
        return 0;
    }
    s_u.h = h;                      // close_stream's from here
    if (status != 206 && status != 200) {
        return fail("http %d", status);
    }
    char tag[MOY_HTTPC_ETAG];
    moy_httpc_etag(h, tag);
    uint32_t file = s_u.whole ? s_u.whole : s_u.st.dl_total;
    int same = tag[0] != '\0' && s_u.etag[0] != '\0' ? strcmp(tag, s_u.etag) == 0
                                                     : s_u.check_sha;
    if (!same || (status == 206 ? !moy_httpc_rest_of(h, from, file) : clen != file)) {
        return fail("The update changed. Check again.");
    }
    if (status == 200 && ++s_u.repeats > MOY_OTA_WHOLE) {
        return fail(TOO_WEAK);
    }
    s_u.skip = status == 200 ? from : 0;
    s_u.came = moy_net_ms();
    return 1;
}

// A step with no connection: 1 once there is one, 0 while there is none, -1
// with the reason when the download gives up.
static int go_on(void) {
    uint32_t now = moy_net_ms();
    if (now - s_u.fresh >= MOY_OTA_QUIET_MS) {
        return fail(TOO_WEAK);
    }
    try_t *t = s_u.again;
    if (t == NULL) {
        if (!moy_net_open()) {      // the station is down: the driver's to join again
            s_u.tries = 0;
            s_u.due = now;
        }
        if (!moy_net_open() || (int32_t)(now - s_u.due) < 0) {
            moy_net_sleep_ms(MOY_OTA_NAP_MS);
            return 0;
        }
        size_t un = strlen(s_u.url) + 1u;
        t = moy_net_alloc(sizeof(*t));
        if (t == NULL) {
            return fail("no memory");
        }
        memset(t, 0, sizeof(*t));
        t->url = moy_net_alloc(un);
        if (t->url == NULL) {
            moy_net_free(t);
            return fail("no memory");
        }
        memcpy(t->url, s_u.url, un);
        t->from = s_u.st.dl_done + s_u.have;
        if (s_u.tries < 255) {
            s_u.tries++;
        }
        int rc = moy_fetch_job != NULL ? moy_fetch_job(try_run, t) : 1;
        if (rc < 0) {
            try_free(t);
            lost();
            return 0;
        }
        s_u.again = t;
        if (rc > 0) {
            try_run(t);             // no worker in this image: here
        }
        return 0;
    }
    #if !defined(MOY_ON_BOARD)
    if (moy_fetch_run != NULL) {
        moy_fetch_run();
    }
    #endif
    if (__atomic_load_n(&t->state, __ATOMIC_ACQUIRE) != TRY_DONE) {
        moy_net_sleep_ms(MOY_OTA_NAP_MS);
        return 0;
    }
    int h = t->h;
    int r = take_answer(h, t->status, t->clen, t->from);
    t->h = 0;
    try_free(t);
    s_u.again = NULL;
    if (r == 0) {
        lost();
    }
    return r;
}

// `max` bytes, or the last ones, gathered in the buffer over as many calls as
// they take: 1 once they are there, 0 while they are not, -1 for a connection
// that failed with `*err` (0: the body is over and the download is not).
static int gather(uint32_t want, int *err) {
    uint32_t t0 = moy_net_ms();
    while (s_u.have < want) {
        size_t n = s_u.skip ? (s_u.skip < DL_BUF - s_u.have ? s_u.skip : DL_BUF - s_u.have)
                            : want - s_u.have;
        int k = moy_httpc_read_now(s_u.h, s_u.buf + s_u.have, n);
        uint32_t now = moy_net_ms();
        if (k > 0) {
            s_u.came = now;
            if (s_u.skip) {
                s_u.skip -= (uint32_t)k;
            } else {
                s_u.have += (uint32_t)k;
                s_u.fresh = now;
                s_u.tries = s_u.repeats = 0;
                s_u.st.slow = 0;
            }
            if (now - t0 >= MOY_OTA_STEP_MS) {
                break;              // a connection that trickles holds no step
            }
            continue;
        }
        if (k != -MOY_HTTPC_EAGAIN) {
            *err = -k;
            return -1;
        }
        if (now - s_u.came >= MOY_HTTPC_IO_MS) {
            *err = MOY_HTTPC_ETIMEDOUT;
            return -1;
        }
        if (now - s_u.came >= MOY_OTA_SLOW_MS) {
            s_u.st.slow = 1;
        }
        if (now - t0 >= MOY_OTA_STEP_MS) {
            return 0;
        }
        moy_net_sleep_ms(MOY_OTA_POLL_MS);
    }
    return s_u.have >= want;
}

// The digest over all that came: 0, or -1 with the reason.
static int digest(void) {
    uint8_t got[32];
    moy_sha256_final(&s_u.sha, got);
    return memcmp(got, s_u.want, 32) == 0 ? 0 : fail("sha256 mismatch");
}

// The held installer (moy_ota.h, THE INSTALLER'S UPDATE): all of it judged,
// then written a buffer a step. 1 while more remains, 0 once it is all
// written, -1 with the reason.
static int put_held(void) {
    int rc;
    if (s_u.put == 0) {
        conn_close();
        rc = digest();
        if (rc == 0) {
            rc = moy_installer_says(s_u.hold, s_u.st.dl_total, s_u.speaks);
            if (rc != 0) {
                fail("installer refused (errno %d)", -rc);
            }
        }
        if (rc != 0) {
            return dl_failed();
        }
        uint32_t cap;
        rc = moy_inst_open(s_u.st.dl_total, &cap);
        if (rc != 0) {
            sink_fail(rc);
            return dl_failed();
        }
    }
    uint32_t n = s_u.st.dl_total - s_u.put;
    n = n < DL_BUF ? n : DL_BUF;
    rc = moy_inst_write(s_u.hold + s_u.put, n);
    if (rc != 0) {
        sink_fail(rc);
        return dl_failed();
    }
    s_u.put += n;
    if (s_u.put < s_u.st.dl_total) {
        return 1;
    }
    moy_net_free(s_u.hold);
    s_u.hold = NULL;
    s_u.check_sha = 0;              // done above
    return 0;
}

int moy_ota_dl_step(uint32_t max) {
    if (!ota_ready()) {
        return -1;
    }
    if (s_u.st.phase != MOY_OTA_FETCHING || s_u.url == NULL) {
        return 0;
    }
    if (max == 0 || max > DL_BUF) {
        max = DL_BUF;
    }
    // A body of known size ends at its size, never at a read past it: on the
    // boards' lwIP a plain-HTTP socket reports its close as end of stream once,
    // and every read after that fails ENOTCONN.
    if (s_u.st.dl_total) {
        uint32_t left = s_u.st.dl_done < s_u.st.dl_total
                        ? s_u.st.dl_total - s_u.st.dl_done : 0;
        if (left == 0) {
            return s_u.hold != NULL ? put_held() : 0;
        }
        if (max > left) {
            max = left;
        }
    }
    if (s_u.h <= 0) {
        int r = go_on();
        return r < 0 ? dl_failed() : 1;
    }
    int err = 0;
    int r = gather(max, &err);
    if (r == 0) {
        return 1;
    }
    if (r < 0) {
        // A file served whole and shorter than the update said is no broken
        // connection.
        int short_file = err == 0 && s_u.whole != 0
                         && s_u.st.dl_done + s_u.have >= s_u.whole;
        if (can_go_on() && !short_file) {
            lost();
            return 1;
        }
        if (err != 0) {
            fail("read failed (errno %d)", err);
            return dl_failed();
        }
        if (s_u.have == 0) {
            return 0;
        }
    }
    uint32_t got = s_u.have;
    s_u.have = 0;
    moy_sha256_update(&s_u.sha, s_u.buf, got);
    if (sink_put((const uint8_t *)s_u.buf, got) != 0) {
        return dl_failed();
    }
    s_u.st.dl_done += got;
    return 1;
}

int moy_ota_dl_finish(void) {
    if (!ota_ready()) {
        return -1;
    }
    if (s_u.st.phase != MOY_OTA_FETCHING) {
        return s_u.st.phase == MOY_OTA_VERIFIED ? 0 : -1;
    }
    close_stream();
    if (s_u.st.sink == MOY_OTA_SINK_C6 && c6_put(NULL, 0, 1) != 0) {
        fail("c6 write refused");
        return dl_failed();
    }
    if ((s_u.st.dl_total && s_u.st.dl_done != s_u.st.dl_total) || s_u.hold != NULL) {
        fail("size %u/%u", (unsigned)s_u.st.dl_done, (unsigned)s_u.st.dl_total);
        return dl_failed();
    }
    if (s_u.check_sha) {
        if (digest() != 0) {
            return dl_failed();
        }
    }
    if (s_u.st.sink == MOY_OTA_SINK_SLOT) {
        int rc = moy_slot_close();
        if (rc != 0) {
            fail("image refused (errno %d)", -rc);
            s_u.st.phase = MOY_OTA_FAILED;
            s_u.st.done = 0;
            return -1;
        }
    }
    if (s_u.st.sink == MOY_OTA_SINK_FILE && file_close(1) != 0) {
        sink_fail(0);
        return dl_failed();
    }
    if (s_u.st.sink == MOY_OTA_SINK_INSTALLER) {
        int rc = moy_inst_close(s_u.speaks);
        if (rc != 0) {
            fail("installer refused (errno %d)", -rc);
            s_u.st.phase = MOY_OTA_FAILED;
            s_u.st.done = 0;
            return -1;
        }
    }
    s_u.st.phase = MOY_OTA_VERIFIED;
    return 0;
}

int moy_ota_dl_file(const char *url, uint32_t size, const char *sha_hex, const char *path) {
    if (!ota_ready()) {
        return -1;
    }
    moy_ota_cancel();
    #if FILE_SINK
    int none = moy_vol_at == NULL;
    #else
    int none = 1;
    #endif
    if (none || path == NULL || strlen(path) >= sizeof(s_u.path)) {
        return fail("no file sink");
    }
    snprintf(s_u.path, sizeof(s_u.path), "%s", path);
    int rc = moy_ota_dl_begin(url, size, sha_hex, MOY_OTA_SINK_FILE);
    if (rc != 0) {
        s_u.path[0] = '\0';
    }
    return rc;
}

int moy_ota_dl_installer(const char *url, uint32_t size, const char *sha_hex,
                         const char *speaks) {
    if (!ota_ready()) {
        return -1;
    }
    moy_ota_cancel();
    if (speaks == NULL || strncmp(speaks, "moyinst1", 8) != 0
        || strlen(speaks) >= sizeof(s_u.speaks)) {
        return fail("bad installer version");
    }
    snprintf(s_u.speaks, sizeof(s_u.speaks), "%s", speaks);
    int rc = moy_ota_dl_begin(url, size, sha_hex, MOY_OTA_SINK_INSTALLER);
    if (rc != 0) {
        s_u.speaks[0] = '\0';
    }
    return rc;
}

void moy_ota_cancel(void) {
    if (!ota_ready()) {
        return;
    }
    close_stream();
    drop_sink();
    if (s_u.st.phase != MOY_OTA_IDLE) {
        s_u.st.phase = MOY_OTA_IDLE;
    }
    s_u.st.done = 0;
    s_u.st.dl_done = 0;
}

int moy_ota_slot_begin(uint32_t size) {
    if (!ota_ready()) {
        return -1;
    }
    moy_ota_cancel();
    memset(&s_u.st, 0, sizeof(s_u.st));
    s_u.st.sink = MOY_OTA_SINK_SLOT;
    if (size == 0) {
        return fail("empty image");
    }
    uint32_t cap = 0;
    int rc = moy_slot_open(size, &cap);
    if (rc == -27 || (rc == 0 && size > cap)) {
        if (rc == 0) {
            moy_slot_abort();
        }
        return fail("image %uK > slot %uK", (unsigned)(size / 1024u), (unsigned)(cap / 1024u));
    }
    if (rc != 0) {
        return sink_fail(rc);
    }
    s_u.st.total = size;
    s_u.first = 1;
    s_u.st.phase = MOY_OTA_WRITING;
    return 0;
}

int moy_ota_slot_write(const void *p, size_t n) {
    if (!ota_ready()) {
        return -1;
    }
    if (s_u.st.phase != MOY_OTA_WRITING) {
        return fail("no install open");
    }
    if (sink_put(p, n) != 0) {
        drop_sink();
        s_u.st.phase = MOY_OTA_FAILED;
        s_u.st.done = 0;
        return -1;
    }
    return 0;
}

int moy_ota_slot_close(void) {
    if (!ota_ready()) {
        return -1;
    }
    if (s_u.st.phase != MOY_OTA_WRITING) {
        return fail("no install open");
    }
    if (s_u.st.done != s_u.st.total) {
        drop_sink();
        s_u.st.phase = MOY_OTA_FAILED;
        return fail("size %u/%u", (unsigned)s_u.st.done, (unsigned)s_u.st.total);
    }
    int rc = moy_slot_close();
    if (rc != 0) {
        s_u.st.phase = MOY_OTA_FAILED;
        return fail("image refused (errno %d)", -rc);
    }
    s_u.st.phase = MOY_OTA_VERIFIED;
    return 0;
}

int moy_ota_activate(char *label, size_t cap) {
    if (!ota_ready()) {
        return -1;
    }
    if (s_u.st.phase != MOY_OTA_VERIFIED || s_u.st.sink != MOY_OTA_SINK_SLOT) {
        return fail("nothing verified to install");
    }
    int rc = moy_slot_boot(label, cap);
    if (rc != 0) {
        return fail("set_boot failed (errno %d)", -rc);
    }
    s_u.st.phase = MOY_OTA_IDLE;
    return 0;
}

int moy_ota_c6_commit(void) {
    if (!ota_ready()) {
        return -1;
    }
    if (s_u.st.phase != MOY_OTA_VERIFIED || s_u.st.sink != MOY_OTA_SINK_C6) {
        return fail("nothing verified to install");
    }
    if (moy_c6_ota_end() != 0) {
        s_u.st.phase = MOY_OTA_FAILED;
        return fail("c6 ota_end refused");
    }
    if (moy_c6_ota_activate() != 0) {
        s_u.st.phase = MOY_OTA_FAILED;
        return fail("c6 activate refused");
    }
    s_u.st.phase = MOY_OTA_IDLE;
    return 0;
}

void moy_net_vm_stop(void) {
    if (s_up != NULL && (s_u.st.phase == MOY_OTA_FETCHING || s_u.st.phase == MOY_OTA_WRITING)) {
        moy_ota_cancel();
    }
    // The VM's clients only: the worker's and the media service's are their
    // tasks', which run on through the stop and close their own.
    for (int i = 0; s_cl != NULL && i < VM_SLOTS; i++) {
        if (s_cl[i].open) {
            client_drop(&s_cl[i]);
        }
    }
}
