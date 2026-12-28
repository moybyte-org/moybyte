// moy_vault: an app's secrets (moy_vault.h).

#include "moy_cold.h"
#include "moy_platform.h"

#include "moy_vault.h"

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

// -- NVS: a blob a row, "s0" to "s7", its text's bytes ------------------------------

#ifdef MOY_ON_BOARD
#include "moy_nvs.h"

#define NS "moy_vault"

static void key_of(int i, char key[3]) {
    key[0] = 's';
    key[1] = (char)('0' + i);
    key[2] = '\0';
}

static int keep(int i, const row_t *r) {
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
    key_of(i, key);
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

// Whether a kept blob is four texts and nothing else.
static int whole(const row_t *r) {
    int ends = 0;
    for (uint16_t i = 0; i < r->n; i++) {
        ends += r->text[i] == '\0';
    }
    return ends == 4 && r->text[r->n - 1u] == '\0';
}

void moy_vault_load(void) {
    nvs_handle_t h;
    if (MOY_SYNC_AT(s_row) != NULL) {
        return;                     // read already
    }
    if (moy_nvs_open(NS, NVS_READONLY, &h) != ESP_OK) {
        return;                     // none was ever kept
    }
    for (int i = 0; i < MOY_VAULT_MAX; i++) {
        char key[3];
        size_t n = 0;
        key_of(i, key);
        if (nvs_get_blob(h, key, NULL, &n) != ESP_OK || n == 0 || n > 1024u) {
            continue;
        }
        row_t *r = moy_net_alloc_lasting(sizeof(row_t) + n);
        if (r == NULL) {
            break;
        }
        r->n = (uint16_t)n;
        if (nvs_get_blob(h, key, r->text, &n) == ESP_OK && whole(r) && MOY_SYNC_TABLE(s_row) != NULL) {
            (*s_row)[i] = r;
        } else {
            wipe(r);
        }
    }
    nvs_close(h);
}
#else
static int keep(int i, const row_t *r) {
    (void)i;
    (void)r;
    return 0;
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

static int find(const char *app, const char *name) {
    for (int i = 0; i < MOY_VAULT_MAX; i++) {
        const row_t *r = row(i);
        if (r != NULL && strcmp(r->text, app) == 0 && strcmp(next(r->text), name) == 0) {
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
        int rc = i < 0 ? 0 : keep(i, NULL);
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
    for (int k = 0; i < 0 && k < MOY_VAULT_MAX; k++) {
        i = row(k) == NULL ? k : -1;
    }
    if (i < 0) {
        return -MOY_VAULT_ENOSPC;
    }
    const char *part[4] = { app, name, at, line };
    size_t n = 0;
    for (int k = 0; k < 4; k++) {
        n += strlen(part[k]) + 1u;
    }
    if (MOY_SYNC_TABLE(s_row) == NULL) {
        return -MOY_VAULT_ENOMEM;
    }
    row_t *r = moy_net_alloc_lasting(sizeof(row_t) + n);
    if (r == NULL) {
        return -MOY_VAULT_ENOMEM;
    }
    r->n = (uint16_t)n;
    char *p = r->text;
    for (int k = 0; k < 4; k++) {
        size_t m = strlen(part[k]) + 1u;
        memcpy(p, part[k], m);
        p += m;
    }
    const row_t *was = row(i);
    if (was != NULL && was->n == r->n && memcmp(was->text, r->text, n) == 0) {
        wipe(r);
        return 0;                   // as it is: no write
    }
    int rc = keep(i, r);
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

int moy_vault_forget(const char *app) {
    int n = 0;
    for (int i = 0; i < MOY_VAULT_MAX; i++) {
        if (row(i) != NULL && strcmp(row(i)->text, app) == 0) {
            int rc = keep(i, NULL);
            if (rc != 0) {
                return rc;
            }
            swap(i, NULL);
            n++;
        }
    }
    return n;
}

size_t moy_vault_line(const char *app, const char *name, const char *url, char *out) {
    char at[MOY_URL_HOST_MAX + 7];
    const char *path;
    size_t n = 0;
    if (!address_of(url, at, &path)) {
        return 0;
    }
    lock();
    int i = find(app, name);
    if (i >= 0) {
        const char *to = next(next(row(i)->text)), *line = next(to);
        if (strcmp(to, at) == 0) {
            n = strlen(line);
            memcpy(out, line, n);
            memcpy(out + n, "\r\n", 3);
            n += 2u;
        }
    }
    unlock();
    return n;
}

void moy_vault_reset(void) {
    for (int i = 0; i < MOY_VAULT_MAX; i++) {
        swap(i, NULL);
    }
}
