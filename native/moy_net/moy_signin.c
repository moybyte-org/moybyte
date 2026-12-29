// moy_signin: the phone's way through a sign-in (moy_signin.h). It reads an
// untrusted request's head.

#include "moy_cold.h"
#include "moy_platform.h"

#include "moy_signin.h"

#include <stdio.h>
#include <string.h>

#include "moy_codec.h"
#include "moy_net.h"
#include "moy_ota.h"
#include "moy_seal.h"

#include "moy_lease.h"
#pragma weak moy_lease_lock
#pragma weak moy_lease_unlock

#define EINVAL_ 22
#define ENOMEM_ 12
#define COOKIE "moy_s"

// Made by the first sign-in and kept (moy_net_alloc_lasting: PSRAM on a board).
typedef struct {
    uint8_t state, why, s256, taken;
    uint32_t since;                     // moy_net_ms of the state's start
    char here[MOY_SIGNIN_HERE];
    char path[MOY_SIGNIN_SECRET], cookie[MOY_SIGNIN_SECRET], said[MOY_SIGNIN_SECRET];   // `said`: OAuth's state
    moy_signin_code_t c;
} signin_t;
static signin_t *s_state;
#define S (*s_state)

static void lock(void) {
    if (moy_lease_lock != NULL) {
        moy_lease_lock();
    }
}

static void unlock(void) {
    if (moy_lease_unlock != NULL) {
        moy_lease_unlock();
    }
}

static void go(int state, int why) {
    S.state = (uint8_t)state;
    S.why = (uint8_t)why;
    S.since = moy_net_ms();
    if (state == MOY_SIGNIN_ENDED) {
        memset(S.path, 0, sizeof S.path);
        memset(S.cookie, 0, sizeof S.cookie);
        memset(S.said, 0, sizeof S.said);
        memset(&S.c, 0, sizeof S.c);
    }
}

// Under the lock: the state now, one past its time ended.
static int now(void) {
    if (s_state == NULL) {
        return MOY_SIGNIN_OFF;
    }
    uint32_t gone = moy_net_ms() - S.since;
    if ((S.state == MOY_SIGNIN_SHOWN && gone >= MOY_SIGNIN_SHOW_MS)
        || ((S.state == MOY_SIGNIN_CLAIMED || S.state == MOY_SIGNIN_BACK) && gone >= MOY_SIGNIN_BACK_MS)) {
        go(MOY_SIGNIN_ENDED, MOY_SIGNIN_WTIME);
    }
    return S.state;
}

static void secret(char out[MOY_SIGNIN_SECRET]) {
    uint8_t r[16];
    moy_seal_random(r, sizeof r);
    moy_hex_encode(r, sizeof r, out);
    out[32] = '\0';
    moy_seal_wipe(r, sizeof r);
}

static int plain(char c, const char *more) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')
           || (c != '\0' && strchr(more, c) != NULL);
}

static int all_plain(const char *p, size_t n, const char *more) {
    for (size_t i = 0; i < n; i++) {
        if (!plain(p[i], more)) {
            return 0;
        }
    }
    return n > 0;
}

int moy_signin_start(const char *home, const char *here, int s256) {
    int tls;
    char host[MOY_SIGNIN_HOME - 16];                    // as long as moy_vault keeps one
    uint16_t port;
    const char *path;
    size_t hn = strlen(here);
    if (moy_url_parse(home, &tls, host, sizeof host, &port, &path) != 0 || strcmp(path, "/") != 0
        || !all_plain(host, strlen(host), ".-_") || hn >= MOY_SIGNIN_HERE || !all_plain(here, hn, ".:-")) {
        return -EINVAL_;
    }
    if (s_state == NULL && (s_state = moy_net_alloc_lasting(sizeof S)) == NULL) {
        return -ENOMEM_;
    }
    uint8_t r[32];
    lock();
    memset(&S, 0, sizeof S);
    int k = snprintf(S.c.home, sizeof S.c.home, "%s://%s", tls ? "https" : "http", host);
    if (port != (tls ? 443 : 80)) {
        snprintf(S.c.home + k, sizeof S.c.home - (size_t)k, ":%u", (unsigned)port);
    }
    snprintf(S.here, sizeof S.here, "%s", here);
    snprintf(S.c.client, sizeof S.c.client, "http://%s/", here);
    secret(S.path);
    secret(S.cookie);
    secret(S.said);
    S.s256 = s256 != 0;
    if (S.s256) {
        moy_seal_random(r, sizeof r);
        S.c.verifier[moy_b64_encode(r, sizeof r, S.c.verifier, 1)] = '\0';
    }
    go(MOY_SIGNIN_SHOWN, MOY_SIGNIN_WNONE);
    unlock();
    moy_seal_wipe(r, sizeof r);
    return 0;
}

int moy_signin_url(char out[MOY_SIGNIN_URL]) {
    lock();
    int on = now() == MOY_SIGNIN_SHOWN;
    if (on) {
        snprintf(out, MOY_SIGNIN_URL, "http://%s/s/%s", S.here, S.path);
    } else {
        out[0] = '\0';
    }
    unlock();
    return on;
}

int moy_signin_state(int *why) {
    lock();
    int st = now();
    *why = s_state != NULL ? S.why : MOY_SIGNIN_WNONE;
    unlock();
    return st;
}

int moy_signin_on(void) {
    lock();
    int st = now();
    unlock();
    return st >= MOY_SIGNIN_SHOWN && st <= MOY_SIGNIN_BACK;
}

int moy_signin_take(moy_signin_code_t *out) {
    lock();
    int got = now() == MOY_SIGNIN_BACK && !S.taken;
    if (got) {
        *out = S.c;
        memset(S.c.code, 0, sizeof S.c.code);
        memset(S.c.verifier, 0, sizeof S.c.verifier);
        S.taken = 1;
    }
    unlock();
    return got;
}

void moy_signin_stop(void) {
    lock();
    if (s_state != NULL && S.state != MOY_SIGNIN_OFF && S.state != MOY_SIGNIN_ENDED) {
        go(MOY_SIGNIN_ENDED, MOY_SIGNIN_WSTOPPED);
    }
    unlock();
}

// -- the phone's requests -----------------------------------------------------------

// Compared in the same time wherever they differ.
static int same(const char *p, size_t n, const char *want) {
    uint8_t d = 0;
    if (n != 32u || strlen(want) != 32u) {
        return 0;
    }
    for (size_t i = 0; i < 32u; i++) {
        d |= (uint8_t)(p[i] ^ want[i]);
    }
    return d == 0;
}

// Header `name`'s one value: NULL for none, and for two, which a front of the
// server's might read otherwise.
static const char *only(const char *head, size_t n, const char *name, size_t *vn) {
    size_t more;
    const char *v = moy_http_header(head, n, name, vn);
    if (v == NULL || moy_http_header(v, n - (size_t)(v - head), name, &more) != NULL) {
        return NULL;
    }
    while (*vn > 0 && (v[*vn - 1u] == ' ' || v[*vn - 1u] == '\t')) {
        --*vn;
    }
    return v;
}

static int is_ours(const char *head, size_t n) {
    static const size_t cn = sizeof COOKIE;             // with its '='
    size_t vn = 0;
    const char *v = only(head, n, "Cookie", &vn), *e = v != NULL ? v + vn : NULL;
    while (v != NULL && v < e) {
        const char *semi = memchr(v, ';', (size_t)(e - v));
        const char *end = semi != NULL ? semi : e;
        if ((size_t)(end - v) > cn && memcmp(v, COOKIE "=", cn) == 0 && same(v + cn, (size_t)(end - v) - cn, S.cookie)) {
            return 1;
        }
        for (v = semi != NULL ? semi + 1 : e; v < e && *v == ' '; v++) {
        }
    }
    return 0;
}

typedef struct {
    char *p;
    size_t n;
} out_t;

static void put(out_t *o, const char *s) {
    size_t k = strlen(s), room = MOY_SIGNIN_ANSWER - 1u - o->n;
    k = k < room ? k : room;
    memcpy(o->p + o->n, s, k);
    o->n += k;
    o->p[o->n] = '\0';
}

static void put_enc(out_t *o, const char *s) {
    static const char hex[] = "0123456789ABCDEF";
    for (; *s != '\0'; s++) {
        char c[4] = { *s, '\0' };
        if (!plain(*s, "-._~")) {
            c[0] = '%';
            c[1] = hex[(uint8_t)*s >> 4];
            c[2] = hex[(uint8_t)*s & 15u];
            c[3] = '\0';
        }
        put(o, c);
    }
}

static void head_(out_t *o, const char *status) {
    put(o, "HTTP/1.1 ");
    put(o, status);
    put(o, "\r\nCache-Control: no-store\r\nReferrer-Policy: no-referrer\r\nX-Frame-Options: DENY\r\n"
           "X-Content-Type-Options: nosniff\r\nContent-Security-Policy: default-src 'none'; "
           "style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'\r\n"
           "Connection: close\r\n");
}

static size_t page(out_t *o, const char *status, const char *says) {
    static const char top[] = "<!doctype html><meta name=viewport content=\"width=device-width\"><title>Moybyte</title>"
                              "<body style=\"font:20px sans-serif;margin:3em 1.5em;text-align:center\"><p>";
    char k[96];
    head_(o, status);
    snprintf(k, sizeof k, "Content-Type: text/html; charset=utf-8\r\nContent-Length: %u\r\n\r\n",
             (unsigned)(sizeof top - 1u + strlen(says)));
    put(o, k);
    put(o, top);
    put(o, says);
    return o->n;
}

// To the server's sign-in page, with the phone's cookie.
static size_t onward(out_t *o) {
    head_(o, "302 Found");
    put(o, "Set-Cookie: " COOKIE "=");
    put(o, S.cookie);
    put(o, "; Path=/s/");
    put(o, S.path);
    put(o, "; Max-Age=900; HttpOnly; SameSite=Lax\r\nContent-Length: 0\r\nLocation: ");
    put(o, S.c.home);
    put(o, "/auth/authorize?response_type=code&client_id=");
    put_enc(o, S.c.client);
    put(o, "&redirect_uri=");
    put_enc(o, S.c.client);
    put(o, "s%2F");
    put(o, S.path);
    put(o, "%2Fback&state=");
    put(o, S.said);
    if (S.s256) {
        uint8_t d[32];
        char is[MOY_SIGNIN_VERIFIER];
        moy_seal_sha256(S.c.verifier, strlen(S.c.verifier), d);
        is[moy_b64_encode(d, sizeof d, is, 1)] = '\0';
        put(o, "&code_challenge_method=S256&code_challenge=");
        put(o, is);
    }
    put(o, "\r\n\r\n");
    return o->n;
}

// What the QR code opens. It claims nothing: a phone loads a link it was shown
// before its person has tapped it, and keeps no cookie then.
static size_t welcome(out_t *o) {
    char says[640];
    snprintf(says, sizeof says,
             "This connects your console to Home Assistant at<br><b>%s</b>"
             "<p>Sign in with the account made for the console. Admin accounts don't work."
             "<p><a href=\"/s/%s/go\">Continue</a>", S.c.home, S.path);
    return page(o, "200 OK", says);
}

#define SAY_NONE "There is nothing here."
#define SAY_OTHER "Another phone is using this code. Show a new one on the console."
#define SAY_WRONG "That didn't work. Show a new code on the console."
#define SAY_BACK "Almost done. Now look at the console."
#define SAY_DENIED "Not signed in. You can close this page."

static size_t answered(out_t *o, const char *head, size_t n) {
    moy_http_req_t r;
    size_t vn = 0, cn = 0, en = 0;
    int st = now();
    if (moy_http_parse(head, n, &r) != MOY_HTTP_OK || st < MOY_SIGNIN_SHOWN || st > MOY_SIGNIN_BACK) {
        return page(o, "404 Not Found", SAY_NONE);
    }
    const char *v = only(head, r.head_end, "Host", &vn);
    if (v == NULL || vn != strlen(S.here) || memcmp(v, S.here, vn) != 0) {
        return page(o, "404 Not Found", SAY_NONE);
    }
    if (r.method_n != 3 || memcmp(r.method, "GET", 3) != 0) {
        return page(o, "405 Method Not Allowed", SAY_NONE);
    }
    const char *t = r.target, *q = memchr(t, '?', r.target_n);
    size_t pn = q != NULL ? (size_t)(q - t) : r.target_n;
    if (pn < 35u || memcmp(t, "/s/", 3) != 0 || !same(t + 3, 32, S.path)) {
        return page(o, "404 Not Found", SAY_NONE);
    }
    int ours = st != MOY_SIGNIN_SHOWN && is_ours(head, r.head_end);
    int onto = pn == 38u && memcmp(t + 35, "/go", 3) == 0;
    if ((pn == 35u || onto) && q == NULL) {
        if (st != MOY_SIGNIN_SHOWN && !ours) {
            return page(o, "403 Forbidden", SAY_OTHER);
        }
        if (st == MOY_SIGNIN_BACK) {
            return page(o, "200 OK", SAY_BACK);
        }
        if (!onto) {
            return welcome(o);
        }
        if (st == MOY_SIGNIN_SHOWN) {
            go(MOY_SIGNIN_CLAIMED, MOY_SIGNIN_WNONE);
        }
        return onward(o);
    }
    if (pn != 40u || memcmp(t + 35, "/back", 5) != 0) {
        return page(o, "404 Not Found", SAY_NONE);
    }
    if (!ours || !moy_http_query(t, r.target_n, "state", 5, &v, &vn) || !same(v, vn, S.said)) {
        return page(o, "403 Forbidden", SAY_WRONG);
    }
    if (st == MOY_SIGNIN_BACK) {
        return page(o, "200 OK", SAY_BACK);             // the page asked for again: its code is not taken
    }
    const char *c, *e;
    if (moy_http_query(t, r.target_n, "error", 5, &e, &en)) {
        go(MOY_SIGNIN_ENDED, MOY_SIGNIN_WDENIED);
        return page(o, "200 OK", SAY_DENIED);
    }
    if (!moy_http_query(t, r.target_n, "code", 4, &c, &cn) || cn >= MOY_SIGNIN_CODE || !all_plain(c, cn, "-._~")) {
        return page(o, "400 Bad Request", SAY_WRONG);
    }
    memcpy(S.c.code, c, cn);
    S.c.code[cn] = '\0';
    go(MOY_SIGNIN_BACK, MOY_SIGNIN_WNONE);
    return page(o, "200 OK", SAY_BACK);
}

size_t moy_signin_answer(const char *head, size_t n, char out[MOY_SIGNIN_ANSWER]) {
    out_t o = { out, 0 };
    lock();
    size_t k = answered(&o, head, n);
    unlock();
    return k;
}
