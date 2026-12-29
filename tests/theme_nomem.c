// An install of a theme that finds no memory (native/moy_ui/moy_theme.c,
// moy_theme_install): tests/test_theme_loader.py builds the loader with its
// malloc and calloc named t_malloc and t_calloc, which refuse the one call a
// case names, and links it to this over fuzz_theme.c's toolkit stubs.
#include "fuzz_theme.c"

static int calls, refuse;       // calls since 0; the one refused, 0 none
static long live;

void *t_malloc(size_t n) {
    void *p = ++calls == refuse ? NULL : malloc(n);
    live += p != NULL;
    return p;
}

void *t_calloc(size_t k, size_t n) {
    void *p = ++calls == refuse ? NULL : calloc(k, n);
    live += p != NULL;
    return p;
}

void t_free(void *p) {
    live -= p != NULL;
    free(p);
}

static int put(const char *src, int which) {
    uint8_t notes;
    calls = 0;
    refuse = which;
    int rc = moy_theme_install((const uint8_t *)src, strlen(src), &notes);
    refuse = 0;
    return rc;
}

static void row_of(const char *name, int32_t row[MOY_THEME_ROLES]) {
    CHECK(moy_theme_resolve(name, strlen(name), 0, row, NULL) == MOY_THEME_OK);
}

int main(void) {
    static const char A[] = "{\"format\": 2, \"name\": \"one\", \"colors\": {\"dark\": {\"accent\": 9}}}";
    static const char B[] = "{\"format\": 2, \"name\": \"two\", \"colors\": {\"dark\": {\"accent\": 12}}}";
    int refused = 0, rc;
    // The first of all, each of its blocks refused in turn: nothing is installed.
    for (int i = 1; (rc = put(A, i)) != MOY_THEME_OK; i++) {
        CHECK(rc == MOY_THEME_NOMEM && moy_theme_installed() == NULL);
        refused++;
    }
    CHECK(refused == 3);                // its scratch, the slot, the chain's scratch
    long held = live;
    int32_t want[MOY_THEME_ROLES], got[MOY_THEME_ROLES];
    row_of("one", want);
    // One beside an installed one: that one stays, whole.
    CHECK(put(B, 1) == MOY_THEME_NOMEM && strcmp(moy_theme_installed(), "one") == 0);
    row_of("one", got);
    CHECK(memcmp(want, got, sizeof want) == 0 && live == held);
    CHECK(put(B, 0) == MOY_THEME_OK && calls == 1 && live == held);
    CHECK(strcmp(moy_theme_installed(), "two") == 0);
    row_of("two", got);
    CHECK(memcmp(want, got, sizeof want) != 0);
    moy_theme_uninstall();
    CHECK(live == held - 1);
    printf("theme_nomem: %d refused\n", refused);
    return 0;
}
