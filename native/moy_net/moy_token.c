// The console's half of a sign-in: moy_token.h has the contract.

#include "moy_cold.h"
#include <stdio.h>
#include <string.h>

#include "moy_fetch.h"
#include "moy_json.h"
#include "moy_net.h"
#include "moy_ota.h"
#include "moy_seal.h"
#include "moy_signin.h"
#include "moy_sock.h"
#include "moy_token.h"
#include "moy_vault.h"

#define EAGAIN_ 11
#define ANSWER 4096u                    // the most a token's answer is
#define OWNER 0xFFFFFFFEu               // its requests' holder: no process
#define FORM (3u * MOY_VAULT_TOKEN + 3u * MOY_VAULT_CLIENT + 512u)

enum { A_NONE = 0, A_CODE, A_REFRESH, A_REVOKE, A_ORPHAN, A_LOOK };

typedef struct {
    uint8_t want, out, tries;           // out: the server ended it; tries: failed in a row
    uint8_t have;                       // an access token, until `due` at its best
    uint8_t refused;                    // new ones the server refused in a row
    uint64_t next, due, end;            // ask not before; make it again; it ends
    uint64_t since;                     // it was given
    char *held;                         // a refresh token given and not yet kept
} row_t;

// Made by the first sign-in, or by the first use of one that is kept, and kept
// from then on (moy_net_alloc_lasting: PSRAM on a board); a console nobody
// signs in on has none.
typedef struct {
    uint8_t ask, signin, why;           // the request under way; the sign-in's state, and why
    int row;                            // the request's row
    int mine;                           // the vault's row the sign-in asks about
    uint32_t h;
    uint64_t since;
    char app[65], name[MOY_VAULT_NAME], home[MOY_VAULT_ADDRESS], client[MOY_VAULT_CLIENT];
    uint32_t sock;                      // the console's own, while it is WHO; 0: none yet
    int sent;
    char user[MOY_TOKEN_USER];
    char *access;                       // the sign-in's, until the yes
    uint64_t access_end;
    uint8_t no;                         // the person left while the code was being exchanged
    char *orphan;                       // a refresh token no row holds
    char orphan_home[MOY_VAULT_ADDRESS];
    uint8_t orphan_tries;
    uint64_t orphan_next;
    char left[MOY_VAULT_ADDRESS];
    char look[MOY_SIGNIN_HOME];         // the address looked at
    uint8_t looked, look_old, s256;     // how it stands; look_old: asked the older way
    row_t g[MOY_VAULT_GRANTS];
    char text[2 + 65 + MOY_VAULT_NAME + MOY_VAULT_ADDRESS + MOY_TOKEN_USER];    // what _line and _text answer
} state_t;
static state_t *s_state;
#define S (*s_state)

static int made(void) {
    if (s_state == NULL && (s_state = moy_net_alloc_lasting(sizeof S)) != NULL) {
        S.mine = -1;
    }
    return s_state != NULL;
}

static void drop(char **p) {
    if (*p != NULL) {
        moy_seal_wipe(*p, MOY_VAULT_TOKEN);
        moy_net_free(*p);
        *p = NULL;
    }
}

static int keep(char **p, const char *text) {
    drop(p);
    *p = moy_net_alloc(MOY_VAULT_TOKEN);
    if (*p == NULL) {
        return -MOY_VAULT_ENOMEM;
    }
    snprintf(*p, MOY_VAULT_TOKEN, "%s", text);
    return 0;
}

#define STOOD 300000u               // ms an access token was good for, and the refusals before it are over

enum { SILENT = -1, REFUSED = 1 };      // what the last try got, of an answer with neither: 0

static uint32_t patience(int tries, int got) {
    static const uint32_t MS[] = { 5000u, 15000u, 60000u, 300000u };
    int i = tries < 4 ? tries : 3;
    return i < 3 ? MS[i] : got == REFUSED ? 3600000u : got == SILENT ? 60000u : MS[3];
}

static void later(uint8_t *tries, uint64_t *next, int got) {
    *next = moy_net_ms64() + patience(*tries, got);
    *tries = *tries < 200 ? (uint8_t)(*tries + 1u) : *tries;
}

static void row_clear(int i) {
    drop(&S.g[i].held);
    memset(&S.g[i], 0, sizeof S.g[i]);
}

// The row of `app`'s sign-in `name`, or -1; what it is into `out`, the caller's to wipe.
static int row_of(const char *app, const char *name, moy_vault_grant_t *out, int *state) {
    for (int i = 0; i < MOY_VAULT_GRANTS; i++) {
        *state = moy_vault_grant_at(i, out);
        if (*state != MOY_VAULT_NONE && strcmp(out->app, app) == 0 && strcmp(out->name, name) == 0) {
            return i;
        }
    }
    return -1;
}

// -- a request -----------------------------------------------------------------------------

static size_t field(char *out, size_t at, size_t cap, const char *key, const char *v) {
    static const char HEX[] = "0123456789ABCDEF";
    size_t kn = strlen(key);
    if (at + kn + 3u * strlen(v) + 3u > cap) {
        return cap;                     // none is that long: the vault's own rooms
    }
    if (at > 0) {
        out[at++] = '&';
    }
    memcpy(out + at, key, kn);
    at += kn;
    out[at++] = '=';
    for (; *v; v++) {
        unsigned char c = (unsigned char)*v;
        if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
            || c == '-' || c == '_' || c == '.' || c == '~') {
            out[at++] = (char)c;
        } else {
            out[at++] = '%';
            out[at++] = HEX[c >> 4];
            out[at++] = HEX[c & 15];
        }
    }
    return at;
}

// `form` (n bytes, wiped here) posted to `home`'s `path`: 0, or -errno.
static int post(int what, int row, const char *home, const char *path, char *form, size_t n) {
    static const char TYPE[] = "Content-Type: application/x-www-form-urlencoded";
    char url[MOY_VAULT_ADDRESS + 24];
    uint32_t h = 0;
    snprintf(url, sizeof url, "%s%s", home, path);
    int rc = n == 0 || n >= FORM ? -MOY_FETCH_EINVAL
             : moy_fetch_request(OWNER, url, "POST", sizeof TYPE - 1u, (uint32_t)n, ANSWER, "", &h);
    if (rc == 0) {
        moy_fetch_private(h);
        rc = moy_fetch_put(h, TYPE, sizeof TYPE - 1u);
        rc = rc == 0 ? moy_fetch_put(h, form, (uint32_t)n) : rc;
        if (rc != 0) {
            moy_fetch_close(h);
        }
    }
    moy_seal_wipe(form, FORM);
    moy_net_free(form);
    if (rc == 0) {
        S.ask = (uint8_t)what;
        S.row = row;
        S.h = h;
    }
    return rc;
}

static int revoke(int what, int row, const char *home, const char *token) {
    char *form = moy_net_alloc(FORM);
    if (form == NULL) {
        return -MOY_VAULT_ENOMEM;
    }
    return post(what, row, home, "/auth/revoke", form, field(form, 0, FORM, "token", token));
}

static int refresh(int row, const moy_vault_grant_t *g) {
    char *form = moy_net_alloc(FORM);
    if (form == NULL) {
        return -MOY_VAULT_ENOMEM;
    }
    size_t n = field(form, 0, FORM, "grant_type", "refresh_token");
    n = field(form, n, FORM, "refresh_token", g->refresh);
    n = field(form, n, FORM, "client_id", g->client);
    return post(A_REFRESH, row, g->address, "/auth/token", form, n);
}

// A text of the answer a header line can carry whole, into `out`: 1, else 0.
static int member(const char *s, const char *e, const char *key, char *out, size_t cap) {
    const char *v, *ve;
    if (!moy_json_get(s, e, key, &v, &ve) || moy_json_kind(v, ve) != MOY_JSON_STR) {
        return 0;
    }
    size_t n = moy_json_strlen(v, ve);
    if (n == 0 || n >= cap) {
        return 0;
    }
    moy_json_str(v, ve, out);
    out[n] = '\0';
    for (size_t i = 0; i < n; i++) {
        if ((unsigned char)out[i] <= ' ' || (unsigned char)out[i] > '~') {
            moy_seal_wipe(out, cap);
            return 0;
        }
    }
    return 1;
}

typedef struct {
    int status;                         // the HTTP one, 0 for no answer
    int json;
    char access[MOY_VAULT_TOKEN], refresh[MOY_VAULT_TOKEN], error[32];
    uint32_t ms;                        // how long the access token is good
} said_t;

static void read_answer(said_t *a) {
    int err = 0;
    uint32_t n = 0;
    memset(a, 0, sizeof *a);
    if (moy_fetch_state(S.h, &a->status, &n, &err) != MOY_FETCH_DONE) {
        a->status = 0;
        return;
    }
    char *b = n > 0 ? moy_net_alloc(n + 1u) : NULL;
    if (b != NULL && moy_fetch_read(S.h, 0, b, n) == (int)n && moy_json_valid(b, n) == MOY_JSON_OK) {
        const char *s = moy_json_ws(b, b + n), *e = b + n, *v, *ve;
        int64_t secs;
        if (s < e && *s == '{') {
            a->json = 1;
            member(s, e, "access_token", a->access, sizeof a->access);
            member(s, e, "refresh_token", a->refresh, sizeof a->refresh);
            member(s, e, "error", a->error, sizeof a->error);
            if (moy_json_get(s, e, "expires_in", &v, &ve) && moy_json_int(v, ve, &secs) == 1 && secs > 0) {
                a->ms = secs > 86400 ? 86400000u : (uint32_t)secs * 1000u;
            }
        }
    }
    if (b != NULL) {
        moy_seal_wipe(b, n + 1u);
        moy_net_free(b);
    }
}

// -- the address -----------------------------------------------------------------------------

int moy_token_look(const char *typed) {
    if (!made()) {
        return -MOY_VAULT_ENOMEM;
    }
    char url[MOY_SIGNIN_HOME + 8], host[MOY_SIGNIN_HOME - 16];
    const char *path;
    int tls;
    uint16_t port;
    while (*typed == ' ') {
        typed++;
    }
    size_t n = strcspn(typed, " \r\n\t");
    size_t sn = strcspn(typed, "/?#");
    int schemed = sn > 0 && typed[sn - 1u] == ':' && strncmp(typed + sn, "//", 2) == 0;
    S.looked = MOY_LOOK_NONE;
    if (n == 0 || typed[n + strspn(typed + n, " \r\n\t")] != '\0') {
        return -MOY_VAULT_EINVAL;
    }
    // the page a person copied it from goes with its query
    size_t from = schemed ? sn + 2u : 0, end = from + strcspn(typed + from, "/?#");
    end = end < n ? end : n;
    if (end + 8u >= sizeof url) {
        return -MOY_VAULT_EINVAL;
    }
    snprintf(url, sizeof url, "%s%.*s", schemed ? "" : "http://", (int)end, typed);
    for (char *c = url; *c != '\0'; c++) {
        *c = (char)(*c >= 'A' && *c <= 'Z' ? *c + 32 : *c);
    }
    if (moy_url_parse(url, &tls, host, sizeof host, &port, &path) != 0
        || strspn(host, "abcdefghijklmnopqrstuvwxyz0123456789.-_") != strlen(host)) {
        return -MOY_VAULT_EINVAL;
    }
    if (!schemed && strchr(url + 7, ':') == NULL) {
        port = 8123;
    }
    int k = snprintf(S.look, sizeof S.look, "%s://%s", tls ? "https" : "http", host);
    if (port != (tls ? 443 : 80)) {
        snprintf(S.look + k, sizeof S.look - (size_t)k, ":%u", (unsigned)port);
    }
    if (S.ask == A_LOOK) {
        moy_fetch_close(S.h);
        S.ask = A_NONE;
    }
    S.look_old = S.s256 = 0;
    S.looked = MOY_LOOK_BUSY;
    return 0;
}

int moy_token_looked(char *home, int *s256) {
    if (s_state == NULL) {
        return MOY_LOOK_NONE;
    }
    if (S.looked == MOY_LOOK_HOME) {
        snprintf(home, MOY_SIGNIN_HOME, "%s", S.look);
        *s256 = S.s256;
    }
    return S.looked;
}

int moy_token_looking(void) {
    return s_state != NULL ? S.looked : MOY_LOOK_NONE;
}

int moy_token_s256(void) {
    return s_state != NULL && S.looked == MOY_LOOK_HOME && S.s256;
}

static void look(void) {
    char url[MOY_SIGNIN_HOME + 48];
    snprintf(url, sizeof url, "%s%s", S.look,
             S.look_old ? "/auth/providers" : "/.well-known/oauth-authorization-server");
    int rc = moy_fetch_request(OWNER, url, "GET", 0, 0, ANSWER, "", &S.h);
    if (rc == 0) {
        S.ask = A_LOOK;
    } else if (rc != -MOY_FETCH_ENOSPC) {   // every slot is an app's now: soon
        S.looked = rc == -MOY_HTTPC_ETLS ? MOY_LOOK_TLS : MOY_LOOK_SILENT;
    }
}

// Whether the member `key` of the object at `s` is a text that ends as `tail`.
static int ends(const char *s, const char *e, const char *key, const char *tail) {
    const char *v, *ve;
    size_t n = strlen(tail);
    return moy_json_get(s, e, key, &v, &ve) && moy_json_kind(v, ve) == MOY_JSON_STR
           && (size_t)(ve - v) >= n + 2u && memcmp(ve - 1 - n, tail, n) == 0;
}

static void looked(void) {
    int status = 0, err = 0;
    uint32_t n = 0;
    int done = moy_fetch_state(S.h, &status, &n, &err) == MOY_FETCH_DONE;
    char *b = done && n > 0 ? moy_net_alloc(n + 1u) : NULL;
    const char *s = NULL, *e = NULL, *v, *ve, *k, *ke;
    if (b != NULL && moy_fetch_read(S.h, 0, b, n) == (int)n && moy_json_valid(b, n) == MOY_JSON_OK) {
        s = moy_json_ws(b, b + n);
        e = b + n;
        s = s < e && *s == '{' ? s : NULL;
    }
    if (!done && err != MOY_HTTPC_ENOSPC) {
        S.looked = err == MOY_HTTPC_ECERT ? MOY_LOOK_CERT : err == MOY_HTTPC_ETLS ? MOY_LOOK_TLS : MOY_LOOK_SILENT;
    } else if (status >= 300 && status < 400) {
        S.looked = MOY_LOOK_MOVED;
    } else if (!S.look_old) {
        if (status == 200 && s != NULL && ends(s, e, "token_endpoint", "/auth/token")
            && ends(s, e, "authorization_endpoint", "/auth/authorize")) {
            S.looked = MOY_LOOK_HOME;
            if (moy_json_get(s, e, "code_challenge_methods_supported", &v, &ve)
                && moy_json_kind(v, ve) == MOY_JSON_ARR) {
                moy_json_iter_t it;
                moy_json_iter(&it, v, ve);
                while (moy_json_next(&it, &k, &ke, &v, &ve)) {
                    S.s256 |= moy_json_str_is(v, ve, "S256", 4);
                }
            }
        } else {
            S.look_old = 1;                 // asked again, the older way
        }
    } else if (status == 200 && s != NULL && moy_json_get(s, e, "providers", &v, &ve)
               && moy_json_kind(v, ve) == MOY_JSON_ARR) {
        S.looked = MOY_LOOK_HOME;
    } else {
        S.looked = s != NULL && ends(s, e, "code", "onboarding_required") ? MOY_LOOK_NEW : MOY_LOOK_OTHER;
    }
    moy_net_free(b);
}

// -- the sign-in -----------------------------------------------------------------------------

static void ended(int state, int why) {
    if (S.sock != 0) {
        moy_sock_close(S.sock);
        S.sock = 0;
    }
    drop(&S.access);
    S.signin = (uint8_t)state;
    S.why = (uint8_t)why;
    S.mine = -1;
}

// A refresh token no row holds: the server is asked to forget it, a few times.
// One before it that its server never answered about is named instead.
static void left(const char *home);
static void orphan(const char *home, const char *token) {
    if (S.orphan != NULL) {
        left(S.orphan_home);
    }
    if (keep(&S.orphan, token) == 0) {
        snprintf(S.orphan_home, sizeof S.orphan_home, "%s", home);
        S.orphan_tries = 0;
        S.orphan_next = 0;
    }
}

static void left(const char *home) {
    snprintf(S.left, sizeof S.left, "%s", home);
}

int moy_token_left(char *out, size_t cap) {
    if (s_state == NULL) {
        return 0;
    }
    if (S.left[0] == '\0' && S.orphan != NULL && S.orphan_tries > 0) {
        left(S.orphan_home);            // asked, and it has not answered
    }
    if (S.left[0] == '\0') {
        return 0;
    }
    snprintf(out, cap, "%s", S.left);
    S.left[0] = '\0';
    return 1;
}

int moy_token_begin(const char *app, const char *name) {
    if (!made()) {
        return -MOY_VAULT_ENOMEM;
    }
    if (S.ask != A_NONE) {
        if (S.ask == A_CODE) {
            return -EAGAIN_;
        }
        moy_fetch_close(S.h);           // asked again in its time
        S.ask = A_NONE;
    }
    moy_signin_code_t c;
    if (!moy_signin_take(&c)) {
        return -EAGAIN_;
    }
    moy_token_no();
    char *form = moy_net_alloc(FORM);
    int rc = form == NULL ? -MOY_VAULT_ENOMEM : 0;
    if (rc == 0) {
        size_t n = field(form, 0, FORM, "grant_type", "authorization_code");
        n = field(form, n, FORM, "code", c.code);
        n = field(form, n, FORM, "client_id", c.client);
        if (c.verifier[0] != '\0') {
            n = field(form, n, FORM, "code_verifier", c.verifier);
        }
        snprintf(S.app, sizeof S.app, "%s", app);
        snprintf(S.name, sizeof S.name, "%s", name);
        snprintf(S.home, sizeof S.home, "%s", c.home);
        snprintf(S.client, sizeof S.client, "%s", c.client);
        rc = post(A_CODE, -1, c.home, "/auth/token", form, n);
    }
    moy_seal_wipe(&c, sizeof c);
    S.no = 0;
    ended(rc == 0 ? MOY_TOKEN_CODE : MOY_TOKEN_FAILED, rc == 0 ? MOY_TOKEN_WNONE : MOY_TOKEN_WNETWORK);
    return rc;
}

// The code's tokens are here: the refresh token goes into the vault first.
static void coded(said_t *a) {
    int refused = a->status != 0 && a->json && a->error[0] != '\0';
    if (a->status != 200 || !a->json || !a->access[0] || !a->refresh[0] || a->ms == 0) {
        if (a->refresh[0]) {
            orphan(S.home, a->refresh);
        }
        ended(MOY_TOKEN_FAILED, a->status == 0 ? MOY_TOKEN_WNETWORK : refused ? MOY_TOKEN_WCODE : MOY_TOKEN_WANSWER);
        return;
    }
    moy_vault_grant_t g;
    int st, rc;
    if (row_of(S.app, S.name, &g, &st) >= 0 && st == MOY_VAULT_PENDING) {
        orphan(g.address, g.refresh);   // its row is the new one's now
    }
    rc = moy_vault_grant(S.app, S.name, S.home, S.client, a->refresh);
    for (int i = 0; rc == -MOY_VAULT_ENOSPC && i < MOY_VAULT_GRANTS; i++) {
        // room from a row whose server was asked and did not answer
        if (moy_vault_grant_at(i, &g) == MOY_VAULT_PENDING && S.g[i].tries > 0
            && moy_vault_grant_drop(g.app, g.name) == 0) {
            left(g.address);
            row_clear(i);
            rc = moy_vault_grant(S.app, S.name, S.home, S.client, a->refresh);
        }
    }
    int i = rc == 0 ? row_of(S.app, S.name, &g, &st) : -1;
    if (i < 0 || S.no || keep(&S.access, a->access) != 0) {
        if (i < 0) {
            orphan(S.home, a->refresh);     // else its row is taken back
        } else {
            row_clear(i);
        }
        ended(MOY_TOKEN_FAILED, S.no ? MOY_TOKEN_WNO : MOY_TOKEN_WKEEP);
    } else {
        row_clear(i);
        S.mine = i;
        S.signin = MOY_TOKEN_WHO;
        S.sent = 0;
        S.user[0] = '\0';
        S.since = moy_net_ms64();
        S.access_end = S.since + a->ms;
    }
    moy_seal_wipe(&g, sizeof g);
}

// The user of the answer `b`: 0 with their name in S.user, or why not.
static int user_of(const char *b, size_t n) {
    const char *s = moy_json_ws(b, b + n), *v, *ve, *t, *te;
    if (moy_json_valid(b, n) != MOY_JSON_OK || *s != '{' || !moy_json_get(s, b + n, "result", &v, &ve) || *v != '{'
        || !moy_json_get(v, ve, "is_admin", &t, &te)) {
        return MOY_TOKEN_WANSWER;
    }
    // none that does not plainly say "no" is taken for a user who is not
    if (te - t != 5 || memcmp(t, "false", 5) != 0
        || (moy_json_get(v, ve, "is_owner", &t, &te) && (te - t != 5 || memcmp(t, "false", 5) != 0))) {
        return MOY_TOKEN_WADMIN;
    }
    size_t k = 0, len = 0;
    char *name = NULL;
    if (moy_json_get(v, ve, "name", &t, &te) && moy_json_kind(t, te) == MOY_JSON_STR) {
        len = moy_json_strlen(t, te);
        name = moy_net_alloc(len + 1u);
    }
    if (name != NULL) {
        moy_json_str(t, te, name);
        for (size_t i = 0; i < len; i++) {
            unsigned char c = (unsigned char)name[i];
            if (c < ' ' || c == 127) {
                continue;
            }
            size_t w = c < 0x80 ? 1u : c < 0xE0 ? 2u : c < 0xF0 ? 3u : 4u;
            if (k + w >= sizeof S.user || i + w > len) {
                break;                  // whole characters
            }
            memcpy(S.user + k, name + i, w);
            k += w;
            i += w - 1u;
        }
        moy_net_free(name);
    }
    S.user[k] = '\0';
    return 0;
}

int moy_token_user(char out[MOY_TOKEN_USER]) {
    out[0] = '\0';
    if (s_state == NULL) {
        return 0;
    }
    snprintf(out, MOY_TOKEN_USER, "%s", S.user);
    return S.user[0] != '\0' && (S.signin == MOY_TOKEN_ASK || S.signin == MOY_TOKEN_DONE);
}

// The console's own socket a step on.
static void who(void) {
    static const char ASKS[] = "{\"id\":1,\"type\":\"auth/current_user\"}";
    uint64_t gone = moy_net_ms64() - S.since;
    int why, number;
    uint32_t n = 0;
    if (gone >= MOY_TOKEN_WHO_MS) {
        ended(MOY_TOKEN_FAILED, MOY_TOKEN_WNETWORK);
        return;
    }
    if (S.sock == 0) {
        char url[MOY_VAULT_ADDRESS + 24], line[MOY_VAULT_TOKEN + 24];
        snprintf(url, sizeof url, "ws%.*s" MOY_SOCK_HOME, MOY_VAULT_ADDRESS - 5, S.home + 4);
        snprintf(line, sizeof line, "Authorization: Bearer %s", S.access);
        int rc = moy_sock_open_as(OWNER, url, ANSWER, line, &S.sock);
        moy_seal_wipe(line, sizeof line);
        if (rc != 0) {
            S.sock = 0;                 // every one is an app's now: again until the time is over
        }
        return;
    }
    int st = moy_sock_state(S.sock, &why, &number);
    if (moy_sock_next(S.sock, &n) != MOY_SOCK_NONE) {
        char *b = n > 0 && n <= ANSWER ? moy_net_alloc(n) : NULL;
        int got = b != NULL ? moy_sock_read(S.sock, b, n) : 0;
        int bad = got > 0 ? user_of(b, (size_t)got) : MOY_TOKEN_WANSWER;
        moy_net_free(b);
        if (bad != 0) {
            ended(MOY_TOKEN_FAILED, bad);
            return;
        }
        moy_sock_close(S.sock);
        S.sock = 0;
        S.signin = MOY_TOKEN_ASK;
        S.since = moy_net_ms64();
    } else if (st == MOY_SOCK_CLOSED || st < 0) {
        ended(MOY_TOKEN_FAILED, why == MOY_SOCK_WSIGNIN || why == MOY_SOCK_WPROTOCOL ? MOY_TOKEN_WANSWER
                                                                                     : MOY_TOKEN_WNETWORK);
    } else if (st == MOY_SOCK_OPEN && !S.sent) {
        S.sent = moy_sock_send(S.sock, ASKS, sizeof ASKS - 1u) == 0;
    }
}

int moy_token_signin(int *why) {
    if (s_state == NULL) {
        if (why != NULL) {
            *why = MOY_TOKEN_WNONE;
        }
        return MOY_TOKEN_NONE;
    }
    int no = S.signin == MOY_TOKEN_CODE && S.no;
    if (why != NULL) {
        *why = no ? MOY_TOKEN_WNO : S.why;
    }
    return no ? MOY_TOKEN_FAILED : S.signin;
}

static void good_for(int i, const moy_vault_grant_t *g, const char *access, uint64_t end) {
    uint64_t now = moy_net_ms64();
    uint32_t ms = end > now ? (uint32_t)(end - now) : 0;
    row_t *r = &S.g[i];
    r->have = ms > 0 && moy_vault_access(g->app, g->name, access, ms) == 0;
    r->tries = 0;
    r->next = 0;
    r->since = now;
    r->end = end;
    r->due = end - ms / 6u;
}

int moy_token_yes(void) {
    if (s_state == NULL || S.signin != MOY_TOKEN_ASK) {
        return -MOY_VAULT_EINVAL;
    }
    int i = S.mine, rc = moy_vault_grant_yes(S.app, S.name);
    if (rc < 0) {
        ended(MOY_TOKEN_FAILED, MOY_TOKEN_WKEEP);       // its row is still pending
        return rc;
    }
    moy_vault_grant_t g;
    if (moy_vault_grant_at(i, &g) == MOY_VAULT_ACTIVE) {
        good_for(i, &g, S.access, S.access_end);
    }
    moy_seal_wipe(&g, sizeof g);
    ended(MOY_TOKEN_DONE, MOY_TOKEN_WNONE);
    return rc;
}

void moy_token_no(void) {
    if (s_state == NULL) {
        return;
    }
    if (S.signin == MOY_TOKEN_CODE && S.ask == A_CODE) {
        S.no = 1;                       // what its answer brings is taken back
        return;
    }
    if (S.signin == MOY_TOKEN_ASK || S.signin == MOY_TOKEN_WHO) {
        ended(MOY_TOKEN_FAILED, MOY_TOKEN_WNO);
    }
}

// -- the grants ------------------------------------------------------------------------------

int moy_token_want(const char *app, const char *name, int on) {
    moy_vault_grant_t g;
    int st, i = row_of(app, name, &g, &st);
    moy_seal_wipe(&g, sizeof g);
    if (i < 0 || st != MOY_VAULT_ACTIVE || !made()) {
        return MOY_TOKEN_GNONE;
    }
    S.g[i].want = on != 0;
    return moy_token_state(app, name);
}

int moy_token_state(const char *app, const char *name) {
    moy_vault_grant_t g;
    int st, i = row_of(app, name, &g, &st);
    moy_seal_wipe(&g, sizeof g);
    if (i < 0 || st != MOY_VAULT_ACTIVE || !made()) {
        return MOY_TOKEN_GNONE;
    }
    row_t *r = &S.g[i];
    if (moy_vault_was_refused(i) && r->have) {
        moy_vault_access(app, name, "", 0);
        r->have = 0;
        if (moy_net_ms64() - r->since >= STOOD) {
            r->refused = 0;
        }
        later(&r->refused, &r->next, 0);        // a home that refuses each new one is asked ever more seldom
    }
    return r->out ? MOY_TOKEN_OUT : r->have && moy_net_ms64() < r->end ? MOY_TOKEN_READY
           : r->tries > 0 || r->refused > 0 ? MOY_TOKEN_LATER : MOY_TOKEN_SOON;
}

int moy_token_out(const char *app, const char *name) {
    moy_vault_grant_t g;
    int st, i = row_of(app, name, &g, &st), rc = -MOY_VAULT_ENOENT;
    if (i >= 0) {
        rc = st == MOY_VAULT_PENDING ? 0 : moy_vault_grant_back(app, name);
        if (rc == 0 && s_state != NULL) {
            row_clear(i);
        }
    }
    moy_seal_wipe(&g, sizeof g);
    return rc;
}

int moy_token_forget(const char *app, const char *name) {
    moy_vault_grant_t g;
    int st, i = row_of(app, name, &g, &st);
    moy_seal_wipe(&g, sizeof g);
    if (i < 0) {
        return -MOY_VAULT_ENOENT;
    }
    if (st != MOY_VAULT_PENDING || (s_state != NULL && i == S.mine)) {
        return -MOY_VAULT_EACCES;
    }
    if (s_state == NULL) {
        return moy_vault_grant_drop(app, name);
    }
    if (S.ask == A_REVOKE && S.row == i) {
        moy_fetch_close(S.h);
        S.ask = A_NONE;
    }
    row_clear(i);
    return moy_vault_grant_drop(app, name);
}

const char *moy_token_line(int i) {
    moy_vault_grant_t g;
    int st = s_state != NULL && i == S.mine ? MOY_VAULT_NONE : moy_vault_grant_at(i, &g);
    int some = st != MOY_VAULT_NONE && made();
    if (some) {
        snprintf(S.text, sizeof S.text, "%d\t%s\t%s\t%s", st, g.app, g.name, g.address);
    }
    if (st != MOY_VAULT_NONE) {
        moy_seal_wipe(&g, sizeof g);
    }
    return some ? S.text : "";
}

const char *moy_token_text(int what) {
    if (!made()) {
        return "";
    }
    char *out = S.text;
    int s256;
    out[0] = '\0';
    if (what == MOY_TOKEN_THOME) {
        moy_token_looked(out, &s256);
    } else if (what == MOY_TOKEN_TURL) {
        moy_signin_url(out);
    } else if (what == MOY_TOKEN_TUSER && !moy_token_user(out)) {
        out[0] = '\0';
    } else if (what == MOY_TOKEN_TLEFT) {
        moy_token_left(out, sizeof S.text);
    }
    return out;
}

int moy_token_phone(const char *here) {
    return s_state == NULL || S.looked != MOY_LOOK_HOME ? -MOY_VAULT_EINVAL : moy_signin_start(S.look, here, S.s256);
}

static void refreshed(int i, const moy_vault_grant_t *g, said_t *a) {
    row_t *r = &S.g[i];
    if (a->status == 200 && a->json && a->access[0] && a->ms > 0) {
        if (a->refresh[0] && strcmp(a->refresh, g->refresh) != 0
            && moy_vault_grant_turn(g->app, g->name, a->refresh) != 0) {
            keep(&r->held, a->refresh);     // kept before anything it gave is used
            later(&r->tries, &r->next, 0);
            return;
        }
        good_for(i, g, a->access, moy_net_ms64() + a->ms);
        return;
    }
    if (a->status == 400 && strcmp(a->error, "invalid_grant") == 0) {
        r->out = 1;
        r->have = 0;
        moy_vault_access(g->app, g->name, "", 0);
        return;
    }
    later(&r->tries, &r->next, a->status == 0 ? SILENT : a->status >= 400 && a->status < 500 ? REFUSED : 0);
}

// The request under way has its answer, or none.
static void answered(void) {
    said_t a;
    moy_vault_grant_t g;
    int what = S.ask, i = S.row;
    if (what == A_LOOK) {
        looked();
        moy_fetch_close(S.h);
        S.ask = A_NONE;
        for (i = 0; S.looked == MOY_LOOK_HOME && i < MOY_VAULT_GRANTS; i++) {
            if (moy_vault_grant_at(i, &g) == MOY_VAULT_PENDING && strcmp(g.address, S.look) == 0) {
                S.g[i].next = 0;        // it is there: what waits for it goes back now
            }
        }
        moy_seal_wipe(&g, sizeof g);
        return;
    }
    read_answer(&a);
    moy_fetch_close(S.h);
    S.ask = A_NONE;
    if (what == A_CODE) {
        coded(&a);
    } else if (what == A_ORPHAN) {
        if (a.status != 0) {
            drop(&S.orphan);
        }
    } else {
        int st = moy_vault_grant_at(i, &g);
        if (what == A_REFRESH && st == MOY_VAULT_ACTIVE) {
            refreshed(i, &g, &a);
        } else if (what == A_REVOKE && st == MOY_VAULT_PENDING) {
            if (a.status == 0 || a.status >= 500 || moy_vault_grant_drop(g.app, g.name) != 0) {
                later(&S.g[i].tries, &S.g[i].next, 0);
            } else {
                row_clear(i);
            }
        }
        moy_seal_wipe(&g, sizeof g);
    }
    moy_seal_wipe(&a, sizeof a);
}

// Row `i`'s next request, where it is time for one: 1 when one is under way.
static int row_ask(int i, uint64_t now, int *busy) {
    row_t *r = &S.g[i];
    moy_vault_grant_t g;
    int st = moy_vault_grant_at(i, &g), rc = 1;
    if (st == MOY_VAULT_NONE) {
        if (r->want || r->tries || r->have || r->out || r->held != NULL) {
            row_clear(i);
        }
    } else if (st == MOY_VAULT_PENDING && i != S.mine) {
        *busy = 1;
        if (now >= r->next) {
            rc = revoke(A_REVOKE, i, g.address, g.refresh);
        }
    } else if (st == MOY_VAULT_ACTIVE && r->want && !r->out) {
        *busy = 1;
        moy_token_state(g.app, g.name);         // one refused goes
        if (now >= r->next && (!r->have || now >= r->due)) {
            if (r->held != NULL && moy_vault_grant_turn(g.app, g.name, r->held) == 0) {
                snprintf(g.refresh, sizeof g.refresh, "%s", r->held);
                drop(&r->held);
            }
            rc = r->held != NULL ? -MOY_VAULT_EIO : refresh(i, &g);
        }
    }
    if (rc < 0) {
        later(&r->tries, &r->next, 0);
    }
    moy_seal_wipe(&g, sizeof g);
    return rc == 0;
}

int moy_token_tick(void) {
    if (!made()) {
        return 1;                       // no memory for it now: at the next
    }
    if (S.ask != A_NONE) {
        uint32_t n;
        int status, err, st = moy_fetch_state(S.h, &status, &n, &err);
        if (st == MOY_FETCH_QUEUED || st == MOY_FETCH_RUNNING || st == MOY_FETCH_FILLING) {
            return 1;
        }
        answered();
        return 1;
    }
    uint64_t now = moy_net_ms64();
    if (S.signin == MOY_TOKEN_ASK && (now - S.since >= MOY_TOKEN_ASK_MS || now >= S.access_end)) {
        moy_token_no();
    }
    if (S.signin == MOY_TOKEN_WHO) {
        who();
    }
    int busy = S.signin == MOY_TOKEN_ASK || S.signin == MOY_TOKEN_WHO;
    if (S.looked == MOY_LOOK_BUSY) {        // a person waits for it
        look();
        return 1;
    }
    if (S.orphan != NULL) {
        busy = 1;
        if (S.orphan_tries >= 4u) {
            left(S.orphan_home);
            drop(&S.orphan);
        } else if (now >= S.orphan_next) {
            later(&S.orphan_tries, &S.orphan_next, 0);
            if (revoke(A_ORPHAN, -1, S.orphan_home, S.orphan) == 0) {
                return 1;
            }
        }
    }
    for (int i = 0; i < MOY_VAULT_GRANTS; i++) {
        if (row_ask(i, now, &busy)) {
            return 1;
        }
    }
    return busy;
}

void moy_token_reset(void) {
    if (s_state == NULL) {
        return;
    }
    if (S.ask != A_NONE) {
        moy_fetch_close(S.h);
    }
    ended(MOY_TOKEN_NONE, MOY_TOKEN_WNONE);
    drop(&S.orphan);
    for (int i = 0; i < MOY_VAULT_GRANTS; i++) {
        row_clear(i);
    }
    memset(&S, 0, sizeof S);
    S.mine = -1;
}
