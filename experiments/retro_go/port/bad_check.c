// check_bad.py's program: a system's module, its core and frontend as they
// are, over stand-ins for the cart's verbs, with no console and under the
// address sanitizer. It opens the file it is given, in the folder it runs in,
// and plays UPDATES updates of one and two frames over buttons it makes up.
//
//     bad_check FILE UPDATES
//
// What the module writes on the screen goes to stdout, a line for each new
// text; every picture is read to its end, as the console reads it.
#include <dirent.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "moybyte/cart.h"

static const char *g_file;
static int g_update, g_moving;
static uint32_t g_first, g_seen;

static void look(const uint16_t *frame, int n) {
    uint32_t h = 2166136261u;
    for (int i = 0; i < n; i++) {
        h = (h ^ frame[i]) * 16777619u;
    }
    if (g_seen++ == 0) {
        g_first = h;
    }
    g_moving |= h != g_first;
}

void moy_blit565(const uint16_t *frame) {
    look(frame, 320 * 240);
}

int moy_cart_blit565_sized(const uint16_t *frame, int w, int h, int x, int y, int rw, int rh) {
    (void)x, (void)y, (void)rw, (void)rh;
    look(frame, w * h);
    return 1;
}

void moy_cls(int32_t c) {
    (void)c;
}

void moy_rect(int32_t x, int32_t y, int32_t w, int32_t h, int32_t c) {
    (void)x, (void)y, (void)w, (void)h, (void)c;
}

void moy_print(const char *s, int32_t len, int32_t x, int32_t y, int32_t c) {
    static uint32_t said[64];
    static int n;
    (void)y, (void)c;
    uint32_t h = 2166136261u;
    for (int32_t i = 0; i < len; i++) {
        h = (h ^ (uint8_t)s[i]) * 16777619u;
    }
    for (int i = 0; i < n; i++) {
        if (said[i] == h) {
            return;
        }
    }
    if (n < 64) {
        said[n++] = h;
    }
    printf("says: %.*s%s\n", (int)len, s, x + 8 * len > 320 ? " (past the screen's edge)" : "");
}

int32_t moy_btn(int32_t b, int32_t player) {
    if (player != 0 || g_update < 30) {
        return 0;
    }
    uint32_t r = (uint32_t)(g_update / 8) * 2654435761u ^ (uint32_t)b * 40503u;
    return (r * 1103515245u + 12345u) >> 30 == 0;
}

int32_t moy_btnp(int32_t b, int32_t player) {
    (void)b, (void)player;
    return 0;
}

int32_t moy_players(void) {
    return 1;
}

int32_t moy_pmem(int32_t cell, int32_t value, int32_t set) {
    (void)cell, (void)value, (void)set;
    return 0;
}

int32_t moy_cfg(const char *key, int32_t n, char *dst, int32_t len) {
    (void)key, (void)n, (void)dst, (void)len;
    return 0;
}

int32_t moy_read(const char *name, int32_t name_len, int32_t offset, void *dst, int32_t n) {
    char path[256];
    if (name_len <= 0 || name_len >= (int32_t)sizeof path) {
        return -1;
    }
    memcpy(path, name, (size_t)name_len);
    path[name_len] = 0;
    FILE *f = fopen(path, "rb");
    if (f == NULL) {
        return -1;
    }
    fseek(f, 0, SEEK_END);
    int32_t got = (int32_t)ftell(f);
    if (dst != NULL) {
        fseek(f, offset, SEEK_SET);
        got = (int32_t)fread(dst, 1, (size_t)n, f);
    }
    fclose(f);
    return got;
}

int32_t moy_write(const char *path, int32_t n, const void *data, int32_t len) {
    const volatile uint8_t *p = data;
    (void)path, (void)n;
    for (int32_t i = 0; i < len; i++) {
        (void)p[i];
    }
    return 0;
}

// The file as the console opened the cart with it, and those of its Roms folder.
int32_t moy_list(const char *prefix, int32_t prefix_len, int32_t index, char *dst, int32_t n) {
    if (prefix_len == 5 && memcmp(prefix, "Roms/", 5) == 0) {
        DIR *d = opendir("Roms");
        struct dirent *e = NULL;
        while (d != NULL && index >= 0 && (e = readdir(d)) != NULL) {
            index -= e->d_name[0] != '.';
        }
        int32_t len = e == NULL ? -1 : snprintf(dst, (size_t)n, "Roms/%s", e->d_name);
        if (d != NULL) {
            closedir(d);
        }
        return len;
    }
    int32_t len = (int32_t)strlen(g_file);
    if (index != 0 || prefix_len > len || memcmp(prefix, g_file, (size_t)prefix_len) != 0) {
        return -1;
    }
    memcpy(dst, g_file, (size_t)(len < n ? len : n));
    return len;
}

int32_t moy_snd(const int16_t *pcm, int32_t n) {
    const volatile int16_t *p = pcm;
    for (int32_t i = 0; i < n; i++) {
        (void)p[i];
    }
    return n;
}

int32_t moybyte_menuitem(int32_t index, const char *label, uint32_t n) {
    (void)index, (void)label, (void)n;
    return 0;
}

int32_t moybyte_match_digest(int32_t ticks, int32_t digest) {
    (void)ticks, (void)digest;
    return 0;
}

int32_t moy_notify(const char *summary, const char *body) {
    (void)summary, (void)body;
    return 0;
}

int32_t moy_lobby(void) {
    return 0;
}

void moy_quit(void) {
}

int main(int argc, char **argv) {
    if (argc < 3) {
        return 2;
    }
    setvbuf(stdout, NULL, _IOLBF, 0);
    g_file = argv[1];
    init();
    for (int n = atoi(argv[2]); g_update < n; g_update++) {
        update(g_update % 3 ? 0.01667f : 0.03334f);
        draw();
    }
    printf("%s\n", g_seen == 0 ? "no picture" : g_moving ? "played" : "one picture");
    fflush(stdout);
    _exit(0);                           // the module's threads as they stand
}
