// The `http` device API by handle (native/moy_kernel/moy_dev.h's http row): a
// GET, or a request of another method, for a compiled program, on its own task, over this module's client
// (moy_fetch.h), with the process's "http" hold on the radio's book
// (moy_lease.h's THE RADIO) for the handle's life.

#include "moy_cold.h"
#include <string.h>

#include "moy_dev.h"
#include "moy_dev_kinds.h"
#include "moy_fetch.h"
#include "moy_lease.h"
#include "moy_net.h"
#include "moy_vault.h"

#define TAG "http"
#define TAG_N 4u
#define CAP_DEFAULT 16384u

typedef struct {
    uint32_t pid;               // 0: free
    uint32_t req;               // the client's request
    uint32_t at;                // a kept body's next byte
    uint8_t stream;
    uint8_t refused;            // what was written was: the request will never be sent
} http_t;

static http_t *s_http;                  // MOY_DEV_ROWS, made at the first open

// The process's "http" hold let go with its last handle.
static void settle(uint32_t pid) {
    for (uint32_t i = 0; s_http != NULL && i < MOY_DEV_HANDLES; i++) {
        if (s_http[i].pid == pid) {
            return;
        }
    }
    uint32_t mask;
    moy_lease_wifi_release(pid, TAG, TAG_N, &mask);
}

static int32_t http_open(uint32_t slot, uint32_t pid, uint32_t perms, const char *cfg,
                         size_t cn) {
    (void)perms;
    if (MOY_DEV_ROWS(s_http) == NULL) {
        return MOY_DEV_ENOMEM;
    }
    char url[MOY_FETCH_URL_MAX];
    char method[8] = "", secret[MOY_VAULT_NAME] = "";
    bool has_url = false, has_cap = false, has_window = false, has_start = false;
    bool sends = false, named = false;
    int64_t cap = CAP_DEFAULT, window = 0, start = 0, head = 0, body = 0;
    words_t it = { cfg, cfg + cn };
    word_t w;
    int got;
    while ((got = moy_dev_word(&it, &w)) > 0) {
        bool ok;
        if (moy_dev_is(w.k, w.kn, "url")) {
            ok = w.vn > 0 && w.vn < sizeof url;
            if (ok) {
                memcpy(url, w.v, w.vn);
                url[w.vn] = '\0';
                has_url = true;
            }
        } else if (moy_dev_is(w.k, w.kn, "cap")) {
            ok = moy_dev_in_range(&w, 1, MOY_FETCH_CAP_MAX, &cap);
            has_cap = true;
        } else if (moy_dev_is(w.k, w.kn, "window")) {
            ok = moy_dev_in_range(&w, 1, MOY_FETCH_CAP_MAX, &window);
            has_window = true;
        } else if (moy_dev_is(w.k, w.kn, "start")) {
            ok = moy_dev_in_range(&w, 0, UINT32_MAX, &start);
            has_start = true;
        } else if (moy_dev_is(w.k, w.kn, "method")) {
            ok = w.vn > 0 && w.vn < sizeof method;
            if (ok) {
                memcpy(method, w.v, w.vn);
                method[w.vn] = '\0';
            }
        } else if (moy_dev_is(w.k, w.kn, "secret")) {
            ok = w.vn < sizeof secret;
            if (ok) {
                memcpy(secret, w.v, w.vn);
                secret[w.vn] = '\0';
                named = true;
            }
        } else if (moy_dev_is(w.k, w.kn, "head")) {
            ok = moy_dev_in_range(&w, 0, MOY_FETCH_HEAD_MAX, &head);
            sends = true;
        } else if (moy_dev_is(w.k, w.kn, "body")) {
            ok = moy_dev_in_range(&w, 0, MOY_FETCH_BODY_MAX, &body);
            sends = true;
        } else {
            ok = false;
        }
        if (!ok) {
            return MOY_DEV_EBAD;
        }
    }
    if (got < 0 || !has_url || (has_cap && has_window) || (has_start && !has_window)
        || (method[0] == '\0' ? sends || (named && !has_window) : has_window)) {
        return MOY_DEV_EBAD;            // a url, and a body kept or windowed
    }
    http_t *r = &s_http[slot];
    *r = (http_t){ .stream = has_window };
    uint32_t mask;
    int32_t rc = moy_lease_wifi_hold(pid, TAG, TAG_N, &mask);
    if (rc != MOY_LEASE_OK) {
        return rc == MOY_LEASE_FULL ? MOY_DEV_EFULL : MOY_DEV_ENOMEM;
    }
    rc = moy_dev_errno(has_window ? moy_fetch_stream_from(pid, url, (uint32_t)window,
                                                         (uint32_t)start, secret, &r->req)
                       : method[0] != '\0'
                           ? moy_fetch_request(pid, url, method, (uint32_t)head, (uint32_t)body,
                                               (uint32_t)cap, secret, &r->req)
                                  : moy_fetch_open(pid, url, (uint32_t)cap, &r->req));
    if (rc < 0) {
        settle(pid);
        return rc;
    }
    r->pid = pid;
    return 0;
}

static void http_close(uint32_t slot, uint32_t pid) {
    http_t *r = &s_http[slot];
    moy_fetch_close(r->req);
    *r = (http_t){ 0 };
    settle(pid);
}

// The request's state: < 0 for no response (FAILED, *err its errno), 0 while
// it runs, 1 with a response (a stream's head in, or a kept body all come).
static int answer(const http_t *r, int *status, uint32_t *n, int *err) {
    int st = moy_fetch_state(r->req, status, n, err);
    if (st < 0 || st == MOY_FETCH_FAILED) {
        if (st < 0) {
            *err = -st;
        }
        return -1;
    }
    return st == MOY_FETCH_DONE || (r->stream && st == MOY_FETCH_STREAM) ? 1 : 0;
}

static int32_t http_read(uint32_t slot, uint32_t pid, uint8_t *out, size_t cap) {
    (void)pid;
    http_t *r = &s_http[slot];
    int status, err;
    uint32_t n;
    if (cap == 0 || answer(r, &status, &n, &err) <= 0) {
        return 0;
    }
    uint32_t c = cap > INT32_MAX ? (uint32_t)INT32_MAX : (uint32_t)cap;
    int k = r->stream ? moy_fetch_take(r->req, out, c) : moy_fetch_read(r->req, r->at, out, c);
    if (k < 0) {
        return 0;
    }
    if (!r->stream) {
        r->at += (uint32_t)k;
    }
    return k;
}

// The next of what a request sends: `head` bytes of headers, then `body` of
// body, in as many writes as the program likes; the last one sends it.
static int32_t http_write(uint32_t slot, uint32_t pid, const uint8_t *data, size_t n) {
    (void)pid;
    http_t *r = &s_http[slot];
    if (n > MOY_FETCH_HEAD_MAX + MOY_FETCH_BODY_MAX || r->refused) {
        return MOY_DEV_EBAD;
    }
    int rc = moy_fetch_put(r->req, data, (uint32_t)n);
    r->refused = rc < 0;
    return rc < 0 ? moy_dev_errno(rc) : (int32_t)n;
}

// at=<n>: the byte of a kept body the next read starts at.
static int32_t http_set(uint32_t slot, uint32_t pid, const char *cfg, size_t cn) {
    (void)pid;
    http_t *r = &s_http[slot];
    words_t it = { cfg, cfg + cn };
    word_t w;
    int64_t at;
    if (r->stream || moy_dev_word(&it, &w) != 1 || !moy_dev_is(w.k, w.kn, "at")
        || !moy_dev_in_range(&w, 0, MOY_FETCH_CAP_MAX, &at)) {
        return MOY_DEV_EBAD;
    }
    if (moy_dev_word(&it, &w) != 0) {
        return MOY_DEV_EBAD;
    }
    r->at = (uint32_t)at;
    return 0;
}

static int32_t http_get(uint32_t slot, uint32_t pid, const char *what, size_t n,
                       int32_t *v) {
    (void)pid;
    const http_t *r = &s_http[slot];
    int status = 0, err = 0;
    uint32_t len = 0;
    int a = answer(r, &status, &len, &err);
    if (moy_dev_is(what, n, "status")) {
        return a < 0 ? (err == MOY_FETCH_ENOSPC ? MOY_DEV_EFULL
                        : err == MOY_NET_ENET ? MOY_DEV_EABSENT : MOY_DEV_EIO)
                     : moy_dev_value(v, a == 0 ? 0 : status);
    }
    if (moy_dev_is(what, n, "errno")) {
        return moy_dev_value(v, a < 0 ? err : 0);
    }
    if (moy_dev_is(what, n, "length")) {
        return moy_dev_value(v, a > 0 && !r->stream ? (int32_t)len : 0);
    }
    if (moy_dev_is(what, n, "available")) {
        return moy_dev_value(v, a > 0 && r->stream ? (int32_t)len : 0);
    }
    if (moy_dev_is(what, n, "ended")) {
        int st = moy_fetch_state(r->req, &status, &len, &err);
        return moy_dev_value(v, r->stream && st == MOY_FETCH_DONE);
    }
    return MOY_DEV_EBAD;
}

const moy_dev_ops_t moy_dev_http = {
    .open = http_open, .close = http_close, .read = http_read, .write = http_write,
    .set = http_set, .get = http_get,
};
