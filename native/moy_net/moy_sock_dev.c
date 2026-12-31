// A WebSocket by handle (native/moy_kernel/moy_dev.h's socket row): moy_sock's
// calls for a compiled program and a Lua one, on their own task.

#include "moy_cold.h"
#include <string.h>

#include "moy_dev.h"
#include "moy_dev_kinds.h"
#include "moy_sock.h"
#include "moy_vault.h"

static uint32_t *s_h;                   // MOY_DEV_ROWS: each row's socket

static int32_t errno_(int rc) {
    return rc == -MOY_SOCK_EMSGSIZE ? MOY_DEV_EBAD : moy_dev_errno(rc);
}

static int32_t sock_open(uint32_t slot, uint32_t pid, uint32_t perms, const char *cfg, size_t cn) {
    (void)perms;
    char url[MOY_SOCK_URL_MAX] = "", secret[MOY_VAULT_NAME] = "", login[16] = "";
    int64_t first = 0, cap = MOY_SOCK_CAP;
    words_t it = { cfg, cfg + cn };
    word_t w;
    int got;
    if (MOY_DEV_ROWS(s_h) == NULL) {
        return MOY_DEV_ENOMEM;
    }
    while ((got = moy_dev_word(&it, &w)) > 0) {
        char *text = moy_dev_is(w.k, w.kn, "url") ? url : moy_dev_is(w.k, w.kn, "secret") ? secret
                     : moy_dev_is(w.k, w.kn, "login") ? login : NULL;
        if (text != NULL) {
            if (w.vn >= (text == url ? sizeof url : text == login ? sizeof login : sizeof secret)) {
                return MOY_DEV_EBAD;
            }
            memcpy(text, w.v, w.vn);
            text[w.vn] = '\0';
        } else if (!(moy_dev_is(w.k, w.kn, "first") && moy_dev_in_range(&w, 0, MOY_SOCK_QUEUE, &first))
                   && !(moy_dev_is(w.k, w.kn, "cap") && moy_dev_in_range(&w, 1, MOY_SOCK_CAP_MAX, &cap))) {
            return MOY_DEV_EBAD;
        }
    }
    return got < 0 ? MOY_DEV_EBAD
           : errno_(moy_sock_open(pid, url, (uint32_t)first, (uint32_t)cap, secret, login, &s_h[slot]));
}

static void sock_close(uint32_t slot, uint32_t pid) {
    (void)pid;
    moy_sock_close(s_h[slot]);
}

static int32_t sock_read(uint32_t slot, uint32_t pid, uint8_t *out, size_t cap) {
    (void)pid;
    return errno_(moy_sock_read(s_h[slot], out, cap > INT32_MAX ? INT32_MAX : (uint32_t)cap));
}

static int32_t sock_write(uint32_t slot, uint32_t pid, const uint8_t *data, size_t n) {
    (void)pid;
    int rc = n > MOY_SOCK_QUEUE ? -MOY_SOCK_EMSGSIZE : moy_sock_send(s_h[slot], data, (uint32_t)n);
    return rc < 0 ? errno_(rc) : (int32_t)n;
}

static int32_t sock_get(uint32_t slot, uint32_t pid, const char *what, size_t n, int32_t *v) {
    (void)pid;
    uint32_t len;
    int why = 0, number = 0;
    int again = moy_dev_is(what, n, "again");       // (a language's on(), below its message)
    if (again || moy_dev_is(what, n, "news")) {
        int news = again ? moy_sock_again(s_h[slot]) : moy_sock_news(s_h[slot]);
        return news < 0 ? errno_(news) : moy_dev_value(v, news);
    }
    int next = moy_dev_is(what, n, "next"), binary = moy_dev_is(what, n, "binary");
    if (next || binary || moy_dev_is(what, n, "long")) {
        int kind = moy_sock_next(s_h[slot], &len);
        if (kind < 0) {
            return errno_(kind);
        }
        return moy_dev_value(v, !next ? kind == (binary ? MOY_SOCK_BINARY : MOY_SOCK_LONG)
                                : kind == MOY_SOCK_NONE ? -1
                                : len > INT32_MAX ? INT32_MAX : (int32_t)len);
    }
    int st = moy_sock_state(s_h[slot], &why, &number);
    if (st < 0) {
        return errno_(st);
    }
    return moy_dev_is(what, n, "state") ? moy_dev_value(v, st)
           : moy_dev_is(what, n, "why") ? moy_dev_value(v, why)
           : moy_dev_is(what, n, "number") ? moy_dev_value(v, number) : MOY_DEV_EBAD;
}

static int sock_present(void) {
    return moy_sock_present();
}

const moy_dev_ops_t moy_dev_socket = {
    .open = sock_open, .close = sock_close, .read = sock_read, .write = sock_write,
    .get = sock_get, .present = sock_present,
};
