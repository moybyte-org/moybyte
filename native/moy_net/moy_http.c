// The HTTP core's pure half: the request head parser and the response head
// (moy_net.h).

#include "moy_cold.h"
#include <stdio.h>
#include <string.h>
#include <strings.h>

#include "moy_codec.h"
#include "moy_net.h"

static const char *find2(const char *p, const char *end, const char *pat,
                         size_t m) {
    for (; (size_t)(end - p) >= m; p++) {
        if (p[0] == pat[0] && memcmp(p, pat, m) == 0) {
            return p;
        }
    }
    return NULL;
}

static int is_ws(char c) {
    return c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == '\v'
           || c == '\f';
}

static void trim(const char **a, const char **b) {
    while (*a < *b && is_ws(**a)) {
        (*a)++;
    }
    while (*b > *a && is_ws((*b)[-1])) {
        (*b)--;
    }
}

static int is_clen(const char *a, const char *b) {
    static const char want[] = "content-length";
    trim(&a, &b);
    if ((size_t)(b - a) != sizeof(want) - 1) {
        return 0;
    }
    for (size_t i = 0; i < sizeof(want) - 1; i++) {
        char c = a[i];
        if (c >= 'A' && c <= 'Z') {
            c = (char)(c - 'A' + 'a');
        }
        if (c != want[i]) {
            return 0;
        }
    }
    return 1;
}

static uint32_t clen_value(const char *a, const char *b) {
    trim(&a, &b);
    if (a < b && *a == '+') {
        a++;
    }
    if (a == b) {
        return 0;
    }
    uint64_t v = 0;
    for (; a < b; a++) {
        if (*a < '0' || *a > '9') {
            return 0;
        }
        v = v * 10u + (uint64_t)(*a - '0');
        if (v > MOY_HTTP_CLEN_MAX) {
            return 0;
        }
    }
    return (uint32_t)v;
}

int moy_http_parse(const char *buf, size_t n, moy_http_req_t *r) {
    memset(r, 0, sizeof(*r));
    const char *end = buf + n;
    const char *sep = find2(buf, end, "\r\n\r\n", 4);
    size_t nlen = 4;
    if (sep == NULL) {
        sep = find2(buf, end, "\n\n", 2);
        nlen = 2;
    }
    if (sep == NULL) {
        return MOY_HTTP_PARTIAL;
    }
    // The request line: up to the first '\n' (its "\r\n" counts as one break).
    const char *line_end = memchr(buf, '\n', (size_t)(sep - buf));
    if (line_end == NULL) {
        line_end = sep;
    }
    const char *le = line_end;
    if (le < sep && le > buf && le[-1] == '\r') {
        le--;
    }
    const char *sp = memchr(buf, ' ', (size_t)(le - buf));
    if (sp == NULL) {
        return MOY_HTTP_BAD;
    }
    const char *t = sp + 1;
    const char *t_end = memchr(t, ' ', (size_t)(le - t));
    if (t_end == NULL) {
        t_end = le;
    }
    uint32_t clen = 0;
    const char *p = line_end;
    while (p < sep) {
        p++;                                    // past the '\n'
        const char *e = memchr(p, '\n', (size_t)(sep - p));
        if (e == NULL) {
            e = sep;
        }
        const char *ve = e;
        if (ve < sep && ve > p && ve[-1] == '\r') {
            ve--;
        }
        const char *c = memchr(p, ':', (size_t)(ve - p));
        if (c != NULL && c > p && is_clen(p, c)) {
            clen = clen_value(c + 1, ve);
        }
        p = e;
    }
    r->method = buf;
    r->method_n = (size_t)(sp - buf);
    r->target = t;
    r->target_n = (size_t)(t_end - t);
    r->clen = clen;
    r->head_end = (size_t)(sep - buf) + nlen;
    return MOY_HTTP_OK;
}

// A response header's name against `want` (lower case), without regard to
// ASCII case.
static int resp_name_is(const char *s, size_t n, const char *want) {
    size_t w = strlen(want);
    if (n != w) {
        return 0;
    }
    for (size_t i = 0; i < n; i++) {
        char c = s[i];
        if (c >= 'A' && c <= 'Z') {
            c = (char)(c - 'A' + 'a');
        }
        if (c != want[i]) {
            return 0;
        }
    }
    return 1;
}

static int is_sp(char c) {
    return c == ' ' || c == '\t';
}

// Whether a Connection value's comma-separated tokens name `want` (lower
// case), without regard to ASCII case.
static int conn_names(const char *v, const char *ve, const char *want) {
    while (v < ve) {
        const char *t = v, *te = memchr(v, ',', (size_t)(ve - v));
        te = te != NULL ? te : ve;
        v = te + 1;
        while (t < te && is_sp(*t)) {
            t++;
        }
        const char *e = te;
        while (e > t && is_sp(e[-1])) {
            e--;
        }
        if (resp_name_is(t, (size_t)(e - t), want)) {
            return 1;
        }
    }
    return 0;
}

int moy_http_resp_parse(const char *buf, size_t n, moy_http_resp_t *r) {
    memset(r, 0, sizeof(*r));
    size_t end = 0;
    for (size_t i = 3; i < n; i++) {
        if (buf[i - 3] == '\r' && buf[i - 2] == '\n' && buf[i - 1] == '\r' && buf[i] == '\n') {
            end = i + 1u;
            break;
        }
    }
    if (end == 0) {
        return MOY_HTTP_PARTIAL;
    }
    r->head_end = end;
    const char *p = buf, *stop = buf + end - 2u;
    int first = 1, keep = 0, close = 0, sized = 0, coded = 0;
    while (p < stop) {
        const char *eol = p;
        while (eol + 1 < stop + 2 && !(eol[0] == '\r' && eol[1] == '\n')) {
            eol++;
        }
        if (first) {
            first = 0;
            const char *sp = memchr(p, ' ', (size_t)(eol - p));
            if (sp != NULL) {
                int v = 0, digits = 0;
                for (const char *d = sp + 1; d < eol && *d >= '0' && *d <= '9' && digits < 4; d++) {
                    v = v * 10 + (*d - '0');
                    digits++;
                }
                r->status = digits == 3 ? v : 0;
            }
        } else {
            const char *colon = memchr(p, ':', (size_t)(eol - p));
            if (colon != NULL) {
                const char *v = colon + 1, *ve = eol;
                while (v < ve && is_sp(*v)) {
                    v++;
                }
                while (ve > v && is_sp(ve[-1])) {
                    ve--;
                }
                if (resp_name_is(p, (size_t)(colon - p), "content-length")) {
                    uint64_t x = 0;
                    const char *d = v;
                    for (; d < ve && *d >= '0' && *d <= '9'; d++) {
                        x = x * 10u + (uint64_t)(*d - '0');
                        if (x > 0xffffffffu) {
                            break;
                        }
                    }
                    sized = d == ve && d > v && x <= 0xffffffffu;
                    r->clen = sized ? (uint32_t)x : 0;
                } else if (resp_name_is(p, (size_t)(colon - p), "location")) {
                    r->loc = v;
                    r->loc_n = (size_t)(ve - v);
                } else if (resp_name_is(p, (size_t)(colon - p), "connection")) {
                    keep |= conn_names(v, ve, "keep-alive");
                    close |= conn_names(v, ve, "close");
                } else if (resp_name_is(p, (size_t)(colon - p), "transfer-encoding")) {
                    coded = 1;
                }
            }
        }
        p = eol + 2;
    }
    r->keep = (uint8_t)(keep && !close && sized && !coded);
    r->sized = (uint8_t)sized;
    r->coded = (uint8_t)coded;
    return MOY_HTTP_OK;
}

int moy_http_query(const char *target, size_t n, const char *name,
                   size_t name_n, const char **val, size_t *val_n) {
    *val = target;
    *val_n = 0;
    const char *end = target + n;
    const char *q = target ? memchr(target, '?', n) : NULL;
    if (q == NULL) {
        return 0;
    }
    const char *p = q + 1;
    for (;;) {
        const char *amp = memchr(p, '&', (size_t)(end - p));
        const char *pe = amp ? amp : end;
        const char *eq = memchr(p, '=', (size_t)(pe - p));
        const char *ke = eq ? eq : pe;
        if ((size_t)(ke - p) == name_n && memcmp(p, name, name_n) == 0) {
            if (eq) {
                *val = eq + 1;
                *val_n = (size_t)(pe - eq - 1);
            } else {
                *val = pe;
            }
            return 1;
        }
        if (amp == NULL) {
            return 0;
        }
        p = amp + 1;
    }
}

const char *moy_http_reason(int status) {
    switch (status) {
        case 400: return "Bad Request";
        case 403: return "Forbidden";
        case 404: return "Not Found";
        case 405: return "Method Not Allowed";
        case 409: return "Conflict";
        case 429: return "Too Many Requests";
        case 500: return "Server Error";
        case 501: return "Not Implemented";
        case 503: return "Service Unavailable";
        default: return "OK";
    }
}

size_t moy_http_head(char *out, size_t cap, int status, const char *ctype,
                     size_t body_n) {
    int k = snprintf(out, cap,
                     "HTTP/1.1 %d %s\r\n"
                     "Content-Type: %s\r\n"
                     "Content-Length: %lu\r\n"
                     "Cache-Control: no-store\r\n"
                     "Access-Control-Allow-Origin: *\r\n"
                     "Connection: close\r\n\r\n",
                     status, moy_http_reason(status), ctype,
                     (unsigned long)body_n);
    return k < 0 ? 0 : (size_t)k;
}

// -- a WebSocket's upgrade ----------------------------------------------------------

typedef struct {
    uint32_t h[5];
    uint8_t b[64];
} sha1_t;

static uint32_t rol(uint32_t v, int k) {
    return (v << k) | (v >> (32 - k));
}

static void sha1_block(sha1_t *c) {
    uint32_t w[80];
    for (int i = 0; i < 16; i++) {
        w[i] = (uint32_t)c->b[4 * i] << 24 | (uint32_t)c->b[4 * i + 1] << 16
               | (uint32_t)c->b[4 * i + 2] << 8 | c->b[4 * i + 3];
    }
    for (int i = 16; i < 80; i++) {
        w[i] = rol(w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16], 1);
    }
    uint32_t a = c->h[0], b = c->h[1], cc = c->h[2], d = c->h[3], e = c->h[4];
    for (int i = 0; i < 80; i++) {
        uint32_t f, k;
        if (i < 20) {
            f = (b & cc) | (~b & d), k = 0x5A827999u;
        } else if (i < 40) {
            f = b ^ cc ^ d, k = 0x6ED9EBA1u;
        } else if (i < 60) {
            f = (b & cc) | (b & d) | (cc & d), k = 0x8F1BBCDCu;
        } else {
            f = b ^ cc ^ d, k = 0xCA62C1D6u;
        }
        uint32_t t = rol(a, 5) + f + e + k + w[i];
        e = d, d = cc, cc = rol(b, 30), b = a, a = t;
    }
    c->h[0] += a, c->h[1] += b, c->h[2] += cc, c->h[3] += d, c->h[4] += e;
}

static void sha1(const char *p, size_t n, uint8_t out[20]) {
    sha1_t c = {{0x67452301u, 0xEFCDAB89u, 0x98BADCFEu, 0x10325476u, 0xC3D2E1F0u}, {0}};
    size_t k = 0;
    for (size_t i = 0; i < n; i++) {
        c.b[k++] = (uint8_t)p[i];
        if (k == 64) {
            sha1_block(&c);
            k = 0;
        }
    }
    uint64_t bits = (uint64_t)n * 8u;
    c.b[k++] = 0x80;
    if (k > 56) {
        memset(c.b + k, 0, 64 - k);
        sha1_block(&c);
        k = 0;
    }
    memset(c.b + k, 0, 56 - k);
    for (int i = 0; i < 8; i++) {
        c.b[56 + i] = (uint8_t)(bits >> (56 - 8 * i));
    }
    sha1_block(&c);
    for (int i = 0; i < 20; i++) {
        out[i] = (uint8_t)(c.h[i / 4] >> (24 - 8 * (i % 4)));
    }
}

const char *moy_http_header(const char *p, size_t n, const char *name, size_t *vn) {
    size_t ln = strlen(name);
    for (size_t i = 0; i + ln + 1 < n; i++) {
        if ((i == 0 || p[i - 1] == '\n') && strncasecmp(p + i, name, ln) == 0
            && p[i + ln] == ':') {
            const char *v = p + i + ln + 1;
            while (v < p + n && *v == ' ') {
                v++;
            }
            const char *e = v;
            while (e < p + n && *e != '\r' && *e != '\n') {
                e++;
            }
            *vn = (size_t)(e - v);
            return v;
        }
    }
    return NULL;
}

size_t moy_ws_accept(const char *key, size_t kn, char *out) {
    char cat[MOY_WS_KEY_MAX + 36];
    if (kn > MOY_WS_KEY_MAX) {
        return 0;
    }
    memcpy(cat, key, kn);
    memcpy(cat + kn, "258EAFA5-E914-47DA-95CA-C5AB0DC85B11", 36);
    uint8_t dg[20];
    sha1(cat, kn + 36, dg);
    return moy_b64_encode(dg, 20, out, 0);
}
