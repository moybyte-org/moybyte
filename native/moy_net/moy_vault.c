// moy_vault: an app's secrets (moy_vault.h).

#include "moy_cold.h"
#include "moy_platform.h"

#include "moy_proof.h"
#include "moy_vault.h"

#include <stdio.h>
#include <string.h>

#include "moy_fetch.h"
#include "moy_net.h"
#include "moy_ota.h"
#include "moy_sync.h"

// A secret is one block: its size, then app, name, address and line, each
// NUL-ended. The address is kept as `scheme host port` were read: "1" or "0"
// for TLS, the port in five digits, the host in lower case.
typedef struct {
    uint16_t n;                     // the texts' bytes
    char text[];
} row_t;

static row_t *(*s_row)[MOY_VAULT_MAX];      // made with the first secret (moy_sync.h's THE TABLE)

// A grant's texts: app, name, address and client as a secret's, the refresh
// token, and "p" or "a", its state. Beside it its access token, in RAM alone.
#define ROW_TEXTS 4
#define MOY_VAULT_ROW 1536u     // the longest row kept: an app's scripts, twice
#define GRANT_TEXTS 6
static struct {
    row_t *r;
    row_t *access;
    uint32_t from, ms;
    uint32_t lent;                  // which access token this is, no two the same
    uint8_t refused;
} s_grant[MOY_VAULT_GRANTS];

// An app's scripts (THE SCRIPTS): app, "c" or "y", the last ones put, those before them.
#define CODE_TEXTS (2 + MOY_VAULT_VERSIONS)
static row_t *s_code[MOY_VAULT_CODES];

#define HOUSE_TEXTS 3                   // the app that paired, the key as it is typed, the address
#define HOUSE_WAS "moyhome"              // whose a row of the key and the address alone is
static row_t *s_house;

static row_t *row(int i) {
    row_t *(*t)[MOY_VAULT_MAX] = MOY_SYNC_AT(s_row);
    return t != NULL ? (*t)[i] : NULL;
}

#include "moy_lease.h"
#pragma weak moy_lease_lock
#pragma weak moy_lease_unlock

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

static const char *next(const char *s) {
    return s + strlen(s) + 1u;
}

static void wipe(row_t *r) {
    if (r != NULL) {
        memset(r->text, 0, r->n);
        moy_net_free(r);
    }
}

// -- NVS: a blob a row, "s0" to "s7", a grant's "g0" and "g1", scripts' "c0" to "c3", the house "h0" ---

#ifdef MOY_ON_BOARD
#include "moy_nvs.h"

#define NS "moy_vault"

static void key_of(char kind, int i, char key[3]) {
    key[0] = kind;
    key[1] = (char)('0' + i);
    key[2] = '\0';
}

static int keep(char kind, int i, const row_t *r) {
    char key[3];
    nvs_handle_t h;
    if (!moy_nvs_here()) {
        return -MOY_VAULT_EIO;      // a flash write from a PSRAM stack aborts
    }
    nvs_stats_t st;
    if (r != NULL && (nvs_get_stats(NULL, &st) != ESP_OK
                      || st.available_entries < MOY_VAULT_FREE + r->n / 32u + 4u)) {
        return -MOY_VAULT_ENOSPC;
    }
    key_of(kind, i, key);
    if (moy_nvs_open(NS, NVS_READWRITE, &h) != ESP_OK) {
        return -MOY_VAULT_EIO;
    }
    esp_err_t e = r != NULL ? nvs_set_blob(h, key, r->text, r->n) : nvs_erase_key(h, key);
    if (e == ESP_OK || (r == NULL && e == ESP_ERR_NVS_NOT_FOUND)) {
        e = nvs_commit(h);
    }
    nvs_close(h);
    return e == ESP_OK ? 0 : e == ESP_ERR_NVS_NOT_ENOUGH_SPACE ? -MOY_VAULT_ENOSPC : -MOY_VAULT_EIO;
}

// Whether a kept blob is `texts` texts and nothing else.
static int whole(const row_t *r, int texts) {
    int ends = 0;
    for (uint16_t i = 0; i < r->n; i++) {
        ends += r->text[i] == '\0';
    }
    return ends == texts && r->text[r->n - 1u] == '\0';
}

static void shadowed(void);
static row_t *house_was(row_t *r);

static row_t *kept(nvs_handle_t h, char kind, int i, int texts) {
    char key[3];
    size_t n = 0;
    key_of(kind, i, key);
    if (nvs_get_blob(h, key, NULL, &n) != ESP_OK || n == 0 || n > MOY_VAULT_ROW) {
        return NULL;
    }
    row_t *r = moy_net_alloc_lasting(sizeof(row_t) + n);
    if (r == NULL) {
        return NULL;
    }
    r->n = (uint16_t)n;
    if (nvs_get_blob(h, key, r->text, &n) != ESP_OK || !whole(r, texts)) {
        wipe(r);
        return NULL;
    }
    return r;
}

void moy_vault_load(void) {
    static uint8_t read;
    nvs_handle_t h;
    if (read || MOY_SYNC_AT(s_row) != NULL) {
        return;                     // read already
    }
    if (moy_nvs_open(NS, NVS_READONLY, &h) != ESP_OK) {
        return;                     // none was ever kept
    }
    read = 1;
    for (int i = 0; i < MOY_VAULT_MAX; i++) {
        row_t *r = kept(h, 's', i, ROW_TEXTS);
        if (r != NULL && MOY_SYNC_TABLE(s_row) != NULL) {
            (*s_row)[i] = r;
        } else {
            wipe(r);
        }
    }
    for (int i = 0; i < MOY_VAULT_GRANTS; i++) {
        s_grant[i].r = kept(h, 'g', i, GRANT_TEXTS);
    }
    for (int i = 0; i < MOY_VAULT_CODES; i++) {
        s_code[i] = kept(h, 'c', i, CODE_TEXTS);
    }
    s_house = kept(h, 'h', 0, HOUSE_TEXTS);
    if (s_house == NULL) {
        s_house = house_was(kept(h, 'h', 0, HOUSE_TEXTS - 1));
    }
    nvs_close(h);
    shadowed();
}
#else
// A test's flash that refuses: bit n, the n-th write from here on.
uint32_t moy_vault_host_bad;

static int keep(char kind, int i, const row_t *r) {
    (void)kind;
    (void)i;
    (void)r;
    uint32_t bad = moy_vault_host_bad & 1u;
    moy_vault_host_bad >>= 1;
    return bad ? -MOY_VAULT_EIO : 0;
}

void moy_vault_load(void) {
}
#endif

// -- the rows -----------------------------------------------------------------------

static int name_ok(const char *s) {
    size_t n = 0;
    for (; s[n] != '\0'; n++) {
        char c = s[n];
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-')) {
            return 0;
        }
    }
    return n > 0 && n < MOY_VAULT_NAME && strcmp(s, "-") != 0;
}

// `url`'s address as a row keeps it, into `out` (MOY_URL_HOST_MAX + 7), and
// where its path starts in `*path`: 1, or 0 for no URL.
static int address_of(const char *url, char *out, const char **path) {
    int tls;
    uint16_t port;
    if (moy_url_parse(url, &tls, out + 6, MOY_URL_HOST_MAX, &port, path) != 0) {
        return 0;
    }
    out[0] = tls ? '1' : '0';
    for (int i = 5; i > 0; i--, port /= 10u) {
        out[i] = (char)('0' + port % 10u);
    }
    for (char *c = out + 6; *c != '\0'; c++) {
        *c = (char)(*c >= 'A' && *c <= 'Z' ? *c + 32 : *c);
    }
    return 1;
}

static int is(const row_t *r, const char *app, const char *name) {
    return r != NULL && strcmp(r->text, app) == 0 && strcmp(next(r->text), name) == 0;
}

static char state_of(const row_t *r) {
    return r->text[r->n - 2u];
}

static int grant_of(const char *app, const char *name) {
    for (int i = 0; i < MOY_VAULT_GRANTS; i++) {
        if (is(s_grant[i].r, app, name)) {
            return i;
        }
    }
    return -1;
}

// `n` texts as one row, NULL for no memory.
static row_t *made(const char *const *part, int texts) {
    size_t n = 0;
    for (int k = 0; k < texts; k++) {
        n += strlen(part[k]) + 1u;
    }
    row_t *r = moy_net_alloc_lasting(sizeof(row_t) + n);
    if (r != NULL) {
        char *p = r->text;
        r->n = (uint16_t)n;
        for (int k = 0; k < texts; k++) {
            size_t m = strlen(part[k]) + 1u;
            memcpy(p, part[k], m);
            p += m;
        }
    }
    return r;
}

static int find(const char *app, const char *name) {
    for (int i = 0; i < MOY_VAULT_MAX; i++) {
        if (is(row(i), app, name)) {
            return i;
        }
    }
    return -1;
}

static void swap(int i, row_t *r) {
    row_t *(*t)[MOY_VAULT_MAX] = MOY_SYNC_AT(s_row);
    if (t == NULL) {
        return;                     // none was ever kept
    }
    lock();
    row_t *was = (*t)[i];
    (*t)[i] = r;
    unlock();
    wipe(was);
}

int moy_vault_set(const char *app, const char *name, const char *address, const char *line) {
    char at[MOY_URL_HOST_MAX + 7];
    const char *path;
    size_t ln = strlen(line);
    if (app[0] == '\0' || !name_ok(name)) {
        return -MOY_VAULT_EINVAL;
    }
    int i = find(app, name);
    if (ln == 0) {
        int rc = i < 0 ? 0 : keep('s', i, NULL);
        if (i >= 0 && rc == 0) {
            swap(i, NULL);
        }
        return rc;
    }
    if (ln > MOY_VAULT_LINE_MAX || memchr(line, '\n', ln) != NULL
        || !moy_fetch_head_ok(line, (uint32_t)ln) || strlen(address) >= MOY_FETCH_URL_MAX
        || !address_of(address, at, &path) || strcmp(path, "/") != 0) {
        return -MOY_VAULT_EINVAL;
    }
    int g = grant_of(app, name);
    if (g >= 0 && state_of(s_grant[g].r) == 'a') {
        return -MOY_VAULT_EACCES;
    }
    for (int k = 0; i < 0 && k < MOY_VAULT_MAX; k++) {
        i = row(k) == NULL ? k : -1;
    }
    if (i < 0) {
        return -MOY_VAULT_ENOSPC;
    }
    const char *part[ROW_TEXTS] = { app, name, at, line };
    if (MOY_SYNC_TABLE(s_row) == NULL) {
        return -MOY_VAULT_ENOMEM;
    }
    row_t *r = made(part, ROW_TEXTS);
    if (r == NULL) {
        return -MOY_VAULT_ENOMEM;
    }
    const row_t *was = row(i);
    if (was != NULL && was->n == r->n && memcmp(was->text, r->text, r->n) == 0) {
        wipe(r);
        return 0;                   // as it is: no write
    }
    int rc = keep('s', i, r);
    if (rc != 0) {
        wipe(r);
        return rc;
    }
    swap(i, r);
    return 0;
}

int moy_vault_has(const char *app, const char *name) {
    lock();
    int i = find(app, name);
    unlock();
    return i >= 0;
}

// -- the grants ---------------------------------------------------------------------

#ifdef MOY_ON_BOARD
// The power went between a yes and the typed secret's end: it goes now.
static void shadowed(void) {
    for (int i = 0; i < MOY_VAULT_GRANTS; i++) {
        const row_t *r = s_grant[i].r;
        if (r != NULL && state_of(r) == 'a') {
            moy_vault_set(r->text, next(r->text), "", "");
        }
    }
}
#endif

static void access_put(int i, row_t *r, uint32_t ms) {
    static uint32_t which;
    lock();
    which += which == UINT32_MAX ? 2 : 1;       // 0 is a typed secret's
    s_grant[i].lent = which;
    s_grant[i].refused = 0;
    row_t *was = s_grant[i].access;
    s_grant[i].access = r;
    s_grant[i].from = moy_net_ms();
    s_grant[i].ms = ms;
    unlock();
    wipe(was);
}

// Grant `i` kept with another refresh token or state (NULL: gone): 0, or -errno.
static int grant_put(int i, const char *refresh, const char *state) {
    row_t *r = NULL, *was = s_grant[i].r;
    if (state != NULL) {
        const char *part[GRANT_TEXTS];
        part[0] = was->text;
        for (int k = 1; k < GRANT_TEXTS; k++) {
            part[k] = next(part[k - 1]);
        }
        part[4] = refresh != NULL ? refresh : part[4];
        part[5] = state;
        if ((r = made(part, GRANT_TEXTS)) == NULL) {
            return -MOY_VAULT_ENOMEM;
        }
    }
    int rc = keep('g', i, r);
    if (rc != 0) {
        wipe(r);
        return rc;
    }
    lock();
    s_grant[i].r = r;
    unlock();
    wipe(was);
    return 0;
}

static int token_ok(const char *s, size_t cap) {
    size_t n = 0;
    for (; s[n] > ' ' && s[n] < 0x7f && s[n] != '"' && s[n] != '\\'; n++) {
    }
    return s[n] == '\0' && n > 0 && n < cap;
}

int moy_vault_grant(const char *app, const char *name, const char *address, const char *client,
                    const char *refresh) {
    char at[MOY_URL_HOST_MAX + 7];
    const char *path;
    int i = grant_of(app, name);
    if (app[0] == '\0' || strlen(app) >= sizeof(((moy_vault_grant_t *)0)->app) || !name_ok(name)
        || strlen(address) >= MOY_VAULT_ADDRESS || !address_of(address, at, &path) || strcmp(path, "/") != 0
        || !token_ok(client, MOY_VAULT_CLIENT) || !token_ok(refresh, MOY_VAULT_TOKEN)) {
        return -MOY_VAULT_EINVAL;
    }
    if (i >= 0 && state_of(s_grant[i].r) == 'a') {
        return -MOY_VAULT_EEXIST;
    }
    for (int k = 0; i < 0 && k < MOY_VAULT_GRANTS; k++) {
        i = s_grant[k].r == NULL ? k : -1;
    }
    if (i < 0) {
        return -MOY_VAULT_ENOSPC;
    }
    const char *part[GRANT_TEXTS] = { app, name, at, client, refresh, "p" };
    row_t *r = made(part, GRANT_TEXTS);
    if (r == NULL) {
        return -MOY_VAULT_ENOMEM;
    }
    int rc = keep('g', i, r);
    if (rc != 0) {
        wipe(r);
        return rc;
    }
    lock();
    row_t *was = s_grant[i].r;          // a pending one of that name
    s_grant[i].r = r;
    unlock();
    wipe(was);
    return 0;
}

int moy_vault_grant_yes(const char *app, const char *name) {
    int i = grant_of(app, name);
    if (i < 0) {
        return -MOY_VAULT_ENOENT;
    }
    int rc = grant_put(i, NULL, "a");
    return rc != 0 ? rc : moy_vault_set(app, name, "", "") != 0;
}

int moy_vault_grant_turn(const char *app, const char *name, const char *refresh) {
    int i = grant_of(app, name);
    if (i < 0) {
        return -MOY_VAULT_ENOENT;
    }
    char state[2] = { state_of(s_grant[i].r), '\0' };
    return token_ok(refresh, MOY_VAULT_TOKEN) ? grant_put(i, refresh, state) : -MOY_VAULT_EINVAL;
}

int moy_vault_grant_back(const char *app, const char *name) {
    moy_vault_load();
    int i = grant_of(app, name);
    if (i < 0) {
        return -MOY_VAULT_ENOENT;
    }
    access_put(i, NULL, 0);
    int rc = state_of(s_grant[i].r) == 'a' ? moy_vault_set(app, name, "", "") : 0;
    return rc != 0 ? rc : grant_put(i, NULL, "p");
}

int moy_vault_grant_drop(const char *app, const char *name) {
    int i = grant_of(app, name);
    if (i < 0) {
        return -MOY_VAULT_ENOENT;
    }
    access_put(i, NULL, 0);
    // a typed one an active grant shadowed would come back
    int rc = state_of(s_grant[i].r) == 'a' ? moy_vault_set(app, name, "", "") : 0;
    return rc != 0 ? rc : grant_put(i, NULL, NULL);
}

int moy_vault_grant_at(int i, moy_vault_grant_t *out) {
    int st = MOY_VAULT_NONE;
    memset(out, 0, sizeof *out);
    lock();
    const row_t *r = i >= 0 && i < MOY_VAULT_GRANTS ? s_grant[i].r : NULL;
    if (r != NULL) {
        const char *name = next(r->text), *at = next(name), *client = next(at);
        snprintf(out->app, sizeof out->app, "%s", r->text);
        snprintf(out->name, sizeof out->name, "%s", name);
        snprintf(out->address, sizeof out->address, "%s://%s:%d", at[0] == '1' ? "https" : "http", at + 6,
                 (at[1] - '0') * 10000 + (at[2] - '0') * 1000 + (at[3] - '0') * 100 + (at[4] - '0') * 10 + at[5] - '0');
        snprintf(out->client, sizeof out->client, "%s", client);
        snprintf(out->refresh, sizeof out->refresh, "%s", next(client));
        st = state_of(r) == 'a' ? MOY_VAULT_ACTIVE : MOY_VAULT_PENDING;
    }
    unlock();
    return st;
}

int moy_vault_access(const char *app, const char *name, const char *token, uint32_t ms) {
    int i = grant_of(app, name);
    if (i < 0) {
        return -MOY_VAULT_ENOENT;
    }
    if (token[0] == '\0') {
        access_put(i, NULL, 0);
        return 0;
    }
    if (state_of(s_grant[i].r) != 'a') {
        return -MOY_VAULT_EACCES;
    }
    if (!token_ok(token, MOY_VAULT_TOKEN) || ms == 0 || ms > 86400000u) {
        return -MOY_VAULT_EINVAL;
    }
    row_t *r = made(&token, 1);
    if (r == NULL) {
        return -MOY_VAULT_ENOMEM;
    }
    access_put(i, r, ms);
    return 0;
}

int moy_vault_forget(const char *app) {
    int n = 0, bad = 0;
    for (int i = 0; i < MOY_VAULT_MAX; i++) {
        if (row(i) != NULL && strcmp(row(i)->text, app) == 0) {
            int rc = keep('s', i, NULL);
            bad = bad != 0 ? bad : rc;
            swap(i, NULL);
            n++;
        }
    }
    for (int i = 0; i < MOY_VAULT_GRANTS; i++) {
        if (s_grant[i].r == NULL || strcmp(s_grant[i].r->text, app) != 0) {
            continue;
        }
        access_put(i, NULL, 0);
        int rc = state_of(s_grant[i].r) == 'p' ? 0 : grant_put(i, NULL, "p");
        if (rc != 0) {                  // rather none than one a cart of that id inherits
            bad = bad != 0 ? bad : rc;
            if (grant_put(i, NULL, NULL) != 0) {
                s_grant[i].r->text[s_grant[i].r->n - 2u] = 'p';     // until the boot at least
            }
        }
        n++;
    }
    if (s_house != NULL && strcmp(s_house->text, app) == 0) {
        int rc = moy_vault_house_set("", "", "");
        bad = bad != 0 ? bad : rc;
        n++;
    }
    int rc = moy_vault_code_drop(app);
    return bad != 0 ? bad : rc != 0 ? rc : n;
}

// -- the scripts --------------------------------------------------------------------

static int code_row(const char *app) {
    for (int i = 0; i < MOY_VAULT_CODES; i++) {
        if (s_code[i] != NULL && strcmp(s_code[i]->text, app) == 0) {
            return i;
        }
    }
    return -1;
}

// Row `i` kept as versions `v`, the oldest left out until it fits (NULL: gone):
// 0, or -errno.
static int code_put(int i, const char *app, const char *kind, const char *const *v) {
    row_t *r = NULL;
    if (v != NULL) {
        const char *part[CODE_TEXTS] = { app, kind };
        memcpy(part + 2, v, MOY_VAULT_VERSIONS * sizeof v[0]);
        for (int last = CODE_TEXTS - 1;; last--) {
            if ((r = made(part, CODE_TEXTS)) == NULL) {
                return -MOY_VAULT_ENOMEM;
            }
            if (r->n <= MOY_VAULT_ROW) {
                break;
            }
            wipe(r);
            if (last == 2) {
                return -MOY_VAULT_ENOSPC;
            }
            part[last] = "";
        }
    }
    int rc = keep('c', i, r);
    if (rc != 0) {
        wipe(r);
        return rc;
    }
    lock();
    row_t *was = s_code[i];
    s_code[i] = r;
    unlock();
    wipe(was);
    return 0;
}

int moy_vault_code_put(const char *app, int kind, const char *sums) {
    moy_vault_load();
    int i = code_row(app), had = i;
    if (app[0] == '\0' || strlen(app) >= sizeof(((moy_vault_grant_t *)0)->app) || sums[0] == '\0') {
        return -MOY_VAULT_EINVAL;
    }
    for (int k = 0; i < 0 && k < MOY_VAULT_CODES; k++) {
        i = s_code[k] == NULL ? k : -1;
    }
    for (int k = 0; i < 0 && k < MOY_VAULT_CODES; k++) {
        int used = 0;                   // an app that is signed in nowhere gives its row up
        for (int g = 0; g < MOY_VAULT_GRANTS; g++) {
            used |= s_grant[g].r != NULL && strcmp(s_grant[g].r->text, s_code[k]->text) == 0;
        }
        i = used ? -1 : k;
    }
    if (i < 0) {
        return -MOY_VAULT_ENOSPC;
    }
    const char *v[MOY_VAULT_VERSIONS] = { sums, "", "" };
    if (had >= 0 && kind == MOY_VAULT_CHECKED && next(s_code[i]->text)[0] == 'c') {
        const char *was = next(next(s_code[i]->text));
        if (strcmp(was, sums) == 0) {
            return 0;                   // the same update tried again: the row says what it said
        }
        for (int k = 0, n = 1; k < MOY_VAULT_VERSIONS && n < MOY_VAULT_VERSIONS; k++, was = next(was)) {
            if (was[0] != '\0' && strcmp(was, sums) != 0) {
                v[n++] = was;
            }
        }
    }
    return code_put(i, app, kind == MOY_VAULT_CHECKED ? "c" : "y", v);
}

int moy_vault_code_settle(const char *app) {
    int i = code_row(app);
    if (i < 0) {
        return -MOY_VAULT_ENOENT;
    }
    const char *kind = next(s_code[i]->text), *v[MOY_VAULT_VERSIONS] = { next(kind), "", "" };
    return next(v[0])[0] == '\0' ? 0 : code_put(i, app, kind, v);
}

int moy_vault_code_drop(const char *app) {
    moy_vault_load();
    int i = code_row(app);
    return i < 0 ? 0 : code_put(i, NULL, NULL, NULL);
}

static int all_in(const char *sums, const char *known) {
    size_t n = strlen(sums), k = strlen(known);
    for (size_t i = 0; i < n; i += MOY_PROOF_SUM) {
        size_t j = 0;
        while (j + MOY_PROOF_SUM <= k && memcmp(sums + i, known + j, MOY_PROOF_SUM) != 0) {
            j += MOY_PROOF_SUM;
        }
        if (j + MOY_PROOF_SUM > k) {
            return 0;
        }
    }
    return n > 0 && n % MOY_PROOF_SUM == 0;
}

int moy_vault_code_of(const char *app, const char *sums) {
    lock();
    int i = code_row(app), kind = 0;
    if (i >= 0) {
        const char *k = next(s_code[i]->text), *v = next(k);
        for (int j = 0; j < MOY_VAULT_VERSIONS && kind == 0; j++, v = next(v)) {
            kind = !all_in(sums, v) ? 0 : k[0] == 'c' ? MOY_VAULT_CHECKED : MOY_VAULT_SAID_YES;
        }
    }
    unlock();
    return kind;
}

int moy_vault_code_newest(const char *app, const char *sums) {
    lock();
    int i = code_row(app), is = i >= 0 && all_in(sums, next(next(s_code[i]->text)));
    unlock();
    return is;
}

int moy_vault_code_kind(const char *app) {
    moy_vault_load();
    int i = code_row(app);
    return i < 0 ? 0 : next(s_code[i]->text)[0] == 'c' ? MOY_VAULT_CHECKED : MOY_VAULT_SAID_YES;
}

size_t moy_vault_line(const char *app, const char *name, const char *url, int known, char *out,
                      uint32_t *lent) {
    char at[MOY_URL_HOST_MAX + 7];
    const char *path;
    size_t n = 0;
    uint32_t is = 0;
    if (!address_of(url, at, &path)) {
        return 0;
    }
    lock();
    int i = grant_of(app, name);
    if (i >= 0 && state_of(s_grant[i].r) == 'a') {
        if (known && s_grant[i].access != NULL && moy_net_ms() - s_grant[i].from < s_grant[i].ms
            && strcmp(next(next(s_grant[i].r->text)), at) == 0) {
            n = (size_t)snprintf(out, MOY_VAULT_LINE_MAX + 3u, "Authorization: Bearer %s\r\n", s_grant[i].access->text);
            is = s_grant[i].lent;
        }
    } else if ((i = find(app, name)) >= 0) {
        const char *to = next(next(row(i)->text)), *line = next(to);
        if (strcmp(to, at) == 0) {
            n = strlen(line);
            memcpy(out, line, n);
            memcpy(out + n, "\r\n", 3);
            n += 2u;
        }
    }
    unlock();
    if (lent != NULL) {
        *lent = is;
    }
    return n;
}

void moy_vault_refused(uint32_t lent) {
    lock();
    for (int i = 0; lent != 0 && i < MOY_VAULT_GRANTS; i++) {
        if (s_grant[i].access != NULL && s_grant[i].lent == lent) {
            s_grant[i].refused = 1;
        }
    }
    unlock();
}

int moy_vault_was_refused(int i) {
    lock();
    int is = s_grant[i].refused;
    s_grant[i].refused = 0;
    unlock();
    return is;
}

// A row from before the pairing had an app: its two texts under HOUSE_WAS.
static row_t *house_was(row_t *r) {
    row_t *now = r != NULL ? made((const char *const[]){ HOUSE_WAS, r->text, next(r->text) }, HOUSE_TEXTS) : NULL;
    wipe(r);
    return now;
}

#ifndef MOY_ON_BOARD
int moy_vault_host_house_was(const char *key, const char *at) {
    s_house = house_was(made((const char *const[]){ key, at }, HOUSE_TEXTS - 1));
    return s_house != NULL;
}
#endif

int moy_vault_house(const char *app, char *key, size_t kn, char *at, size_t an) {
    key[0] = at[0] = '\0';
    lock();
    int whose = s_house == NULL ? 0 : strcmp(s_house->text, app) == 0 ? 1 : -1;
    if (whose > 0) {
        const char *k = next(s_house->text);
        if (strlen(k) < kn && strlen(next(k)) < an) {
            strcpy(key, k);
            strcpy(at, next(k));
        }
    }
    unlock();
    return whose;
}

int moy_vault_house_set(const char *app, const char *key, const char *at) {
    row_t *r = NULL;
    if (key[0] != '\0') {
        r = made((const char *const[]){ app, key, at }, HOUSE_TEXTS);
        if (r == NULL) {
            return -MOY_VAULT_ENOMEM;
        }
    }
    int rc = keep('h', 0, r);
    if (rc != 0) {
        wipe(r);
        return rc;
    }
    lock();
    row_t *was = s_house;
    s_house = r;
    unlock();
    wipe(was);
    return 0;
}

void moy_vault_reset(void) {
    for (int i = 0; i < MOY_VAULT_MAX; i++) {
        swap(i, NULL);
    }
    for (int i = 0; i < MOY_VAULT_GRANTS; i++) {
        access_put(i, NULL, 0);
        lock();
        row_t *was = s_grant[i].r;
        s_grant[i].r = NULL;
        unlock();
        wipe(was);
    }
    for (int i = 0; i < MOY_VAULT_CODES; i++) {
        lock();
        row_t *was = s_code[i];
        s_code[i] = NULL;
        unlock();
        wipe(was);
    }
    lock();
    row_t *was = s_house;
    s_house = NULL;
    unlock();
    wipe(was);
}
