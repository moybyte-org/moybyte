// The cart's verbs a build of check_gen.py's or check_lines.py's has no use
// for: it is a match's run, which keeps no save and has no row on the pause
// card (moy_rg_save.c, moy_rg_match.c), and calls none but moy_cfg, whose
// console set nothing, and the last.
#include <stdlib.h>
#include <string.h>

#include "moybyte/cart.h"

int32_t moybyte_menuitem(int32_t index, const char *label, uint32_t label_n) {
    (void)index, (void)label, (void)label_n;
    abort();
}

int32_t moy_cfg(const char *key, int32_t key_len, char *dst, int32_t n) {
    // The memory for the game's file, OPENED_KIB of the run's own.
    const char *kib = getenv("OPENED_KIB");
    if (kib == NULL || key_len != 10 || memcmp(key, "opened_kib", 10) != 0 || (int32_t)strlen(kib) > n) {
        return -1;
    }
    memcpy(dst, kib, strlen(kib));
    return (int32_t)strlen(kib);
}

int32_t moy_erase(const char *path, int32_t n) {
    (void)path, (void)n;
    return -1;
}

int32_t moy_write(const char *name, int32_t name_len, const void *data, int32_t n) {
    (void)name, (void)name_len, (void)data, (void)n;
    abort();
}

void moy_rect(int32_t x, int32_t y, int32_t w, int32_t h, int32_t c) {
    (void)x, (void)y, (void)w, (void)h, (void)c;
    abort();
}

void moy_quit(void) {
    abort();
}

// Called every 32 updates.
int32_t moybyte_match_digest(int32_t ticks, int32_t digest) {
    (void)ticks;
    (void)digest;
    return 0;
}
