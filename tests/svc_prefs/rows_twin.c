// The apps' prefs one end of the apps' prefs channel shares (native/moy_net/
// moy_svc_prefs.c), for tests/test_svc_prefs.py: a prefs table over malloc
// (moy_settings.h's THE APPS' PREFS), each row named `<app>_<key>` and kept
// in app <app>'s store (the name's first '_' parts them), set, read and
// deleted by the test.
#include <stdlib.h>
#include <string.h>

#include "moy_settings.h"

static void *zalloc(size_t n) {
    return calloc(1, n);
}

static void release(void *p, size_t n) {
    (void)n;
    free(p);
}

static const moy_htab_mem_t MEM = {zalloc, release};
static moy_prefs_t *P;

void *twin_rows(void) {
    if (P == NULL) {
        P = moy_prefs_new(&MEM);
    }
    return P;
}

// `k`'s app's store (made where `make`), its key in `*key`.
static moy_settings_t *store(const char *k, const char **key, int make) {
    const char *u = strchr(k, '_');
    if (u == NULL) {
        return NULL;
    }
    *key = u + 1;
    return moy_prefs_rows(P, k, (size_t)(u - k), make);
}

int twin_set(const char *k, const char *json) {
    const char *key;
    moy_settings_t *s = store(k, &key, 1);
    return s == NULL ? -1 : moy_settings_set(s, key, strlen(key), json, strlen(json));
}

int twin_delete(const char *k) {
    const char *key;
    moy_settings_t *s = store(k, &key, 0);
    return s != NULL && moy_settings_delete(s, key, strlen(key));
}

// Row `k`'s text into `out` (cap bytes): its length, or -1 where none.
int twin_get(const char *k, char *out, size_t cap) {
    const char *key, *j;
    size_t jn;
    moy_settings_t *s = store(k, &key, 0);
    if (s == NULL || !moy_settings_get(s, key, strlen(key), &j, &jn)) {
        return -1;
    }
    memcpy(out, j, jn < cap ? jn : cap);
    return (int)jn;
}
