// A Lua chunk dumped for a load in place and loaded from its bytes
// (native/moy_lua/lua/MODIFICATIONS.md, "a code vector loaded in place";
// tests/test_lua_fixed.py drives it, under AddressSanitizer).
//
//   lua_fixed dump SRC OUT     SRC compiled and dumped stripped and aligned
//                              (LUA_DUMP_FIXED), or the official format with
//                              `plain` as a fourth word
//   lua_fixed run CHUNK MODE [SHIFT]
//                              CHUNK read into a buffer SHIFT bytes past an
//                              aligned address, loaded with MODE ("bf" in
//                              place, "b" copied), run, and closed: prints how
//                              many of its functions' code lies in the buffer,
//                              of how many, and the global `ans`
//   lua_fixed rom MODE PROBE CHUNK...
//                              each CHUNK read into pages that stay, its image
//                              measured through a reader and built into pages
//                              of its own, both then made read-only; a state
//                              made with the images (MODE "rom"; "bf": none,
//                              each chunk loaded in place as `run` does), each
//                              chunk loaded and run in order, then PROBE's
//                              source: prints the images held, the heap's
//                              bytes after the loads and the global `ans`
//   lua_fixed romcheck CHUNK CUT FLIP
//                              CHUNK's image size measured from its first CUT
//                              bytes (0: all), then built and checked with
//                              byte FLIP of it flipped (-1: none)

#define _DEFAULT_SOURCE             // mmap's MAP_ANONYMOUS under -std=c11
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#include "lobject.h"
#include "lstate.h"
#include "lfunc.h"
#include "lrom.h"

#include <sys/mman.h>
#include <unistd.h>

static int writer(lua_State *L, const void *p, size_t n, void *ud) {
    (void)L;
    return fwrite(p, 1, n, (FILE *)ud) == n ? 0 : 1;
}

typedef struct {
    const char *p;
    size_t n;
} whole_t;

// The whole buffer in one read: the in-place load keeps what it points into.
static const char *reader(lua_State *L, void *ud, size_t *size) {
    (void)L;
    whole_t *w = ud;
    *size = w->n;
    w->n = 0;
    return *size ? w->p : NULL;
}

static void count(const Proto *f, const char *lo, const char *hi, int *in, int *all) {
    const char *c = (const char *)f->code;
    *all += 1;
    if (c >= lo && c + f->sizecode * sizeof(Instruction) <= hi) {
        *in += 1;
        if (!f->fixed) {
            *in = -1000;                    // in the buffer, yet freed as the heap's
        }
    }
    for (int i = 0; i < f->sizep; i++) {
        count(f->p[i], lo, hi, in, all);
    }
}

static int dump(const char *src, const char *out, int plain) {
    lua_State *L = luaL_newstate();
    if (luaL_loadfile(L, src) != LUA_OK) {
        fprintf(stderr, "%s\n", lua_tostring(L, -1));
        return 1;
    }
    FILE *f = fopen(out, "wb");
    int rc = f == NULL || lua_dump(L, writer, f, plain ? 1 : LUA_DUMP_FIXED) != 0;
    if (f != NULL) {
        fclose(f);
    }
    lua_close(L);
    return rc;
}

static int run(const char *path, const char *mode, size_t shift) {
    FILE *f = fopen(path, "rb");
    if (f == NULL) {
        return 1;
    }
    fseek(f, 0, SEEK_END);
    size_t n = (size_t)ftell(f);
    fseek(f, 0, SEEK_SET);
    char *block = aligned_alloc(16, (n + shift + 15) / 16 * 16);
    char *buf = block + shift;
    if (fread(buf, 1, n, f) != n) {
        return 1;
    }
    fclose(f);
    lua_State *L = luaL_newstate();
    luaL_openlibs(L);
    whole_t w = { buf, n };
    if (lua_load(L, reader, &w, "=chunk", mode) != LUA_OK) {
        printf("refused %s\n", lua_tostring(L, -1));
        lua_close(L);
        free(block);
        return 0;
    }
    int in = 0, all = 0;
    count(clLvalue(s2v(L->top.p - 1))->p, buf, buf + n, &in, &all);
    if (lua_pcall(L, 0, 0, 0) != LUA_OK) {
        printf("error %s\n", lua_tostring(L, -1));
        lua_close(L);
        free(block);
        return 0;
    }
    lua_getglobal(L, "ans");
    printf("%d %d %s\n", in, all, lua_tostring(L, -1));
    lua_close(L);                           // frees every proto: never a code vector in place
    free(block);
    return 0;
}

static size_t s_live;                      // the state's bytes, counted

static void *counted(void *ud, void *p, size_t o, size_t n) {
    (void)ud;
    if (p != NULL) {
        s_live -= o;
    }
    if (n == 0) {
        free(p);
        return NULL;
    }
    s_live += n;
    return realloc(p, n);
}

static size_t page_up(size_t n) {
    size_t pg = (size_t)sysconf(_SC_PAGESIZE);
    return (n + pg - 1) / pg * pg;
}

static char *pages(size_t n) {
    void *p = mmap(NULL, page_up(n ? n : 1), PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS,
                   -1, 0);
    return p == MAP_FAILED ? NULL : p;
}

static int read_file(void *ud, void *buf, size_t n) {
    return fread(buf, 1, n, (FILE *)ud) == n ? 0 : 1;
}

static int write_mem(void *ud, size_t off, const void *p, size_t n) {
    memcpy((char *)ud + off, p, n);
    return 0;
}

// CHUNK into read-only pages, and its image beside it (NULL for none).
static const char *load_chunk(const char *path, size_t cut, long flip, size_t *n,
                              const void **img) {
    FILE *f = fopen(path, "rb");
    if (f == NULL) {
        return NULL;
    }
    fseek(f, 0, SEEK_END);
    *n = (size_t)ftell(f);
    fseek(f, 0, SEEK_SET);
    char *buf = pages(*n);
    if (fread(buf, 1, *n, f) != *n) {
        return NULL;
    }
    fseek(f, 0, SEEK_SET);
    size_t size = lua_romsize(read_file, f, cut ? cut : *n);
    fclose(f);
    *img = NULL;
    if (size > 0) {
        char *at = pages(size);
        memset(at, 0xff, size);             // as erased flash
        if (lua_rombuild(buf, *n, at, size, write_mem, at) == LUA_OK) {
            if (flip >= 0 && (size_t)flip < size) {
                at[flip] ^= 0x10;
            }
            *img = at;
        }
        mprotect(at, page_up(size), PROT_READ);
    }
    mprotect(buf, page_up(*n), PROT_READ);
    return buf;
}

static int rom(const char *mode, const char *probe, int count, char **paths) {
    const void *imgs[8] = { 0 };
    const char *bufs[8];
    size_t lens[8];
    int use = 0;
    for (int i = 0; i < count && i < 8; i++) {
        bufs[i] = load_chunk(paths[i], 0, -1, &lens[i], &imgs[i]);
        if (bufs[i] == NULL || imgs[i] == NULL || lua_romcheck(imgs[i], (size_t)-1) == 0) {
            printf("no image %s\n", paths[i]);
            imgs[i] = NULL;
        }
    }
    const void *held[8];
    for (int i = 0; i < count && i < 8; i++) {
        if (imgs[i] != NULL && strcmp(mode, "rom") == 0) {
            held[use++] = imgs[i];
        }
    }
    s_live = 0;
    lua_State *L = lua_newstaterom(counted, NULL, held, use);
    luaL_openlibs(L);
    int nheld = 0;
    for (int i = 0; i < count && i < 8; i++) {
        int rc;
        if (imgs[i] != NULL && lua_romheld(L, imgs[i])) {
            nheld++;
            rc = lua_loadrom(L, imgs[i]);
        } else {
            whole_t w = { bufs[i], lens[i] };
            rc = lua_load(L, reader, &w, "=chunk", "bf");
        }
        if (rc != LUA_OK || lua_pcall(L, 0, 0, 0) != LUA_OK) {
            printf("error %s\n", lua_tostring(L, -1));
            lua_close(L);
            return 0;
        }
    }
    lua_gc(L, LUA_GCCOLLECT);
    size_t after = s_live;
    if (luaL_dofile(L, probe) != LUA_OK) {
        printf("error %s\n", lua_tostring(L, -1));
        lua_close(L);
        return 0;
    }
    lua_getglobal(L, "ans");
    printf("held %d\nheap %zu\nans %s\n", nheld, after, lua_tostring(L, -1));
    lua_close(L);
    return 0;
}

static int romcheck(const char *path, size_t cut, long flip) {
    size_t n;
    const void *img;
    if (load_chunk(path, cut, flip, &n, &img) == NULL) {
        return 1;
    }
    printf("%s\n", img == NULL ? "none" : lua_romcheck(img, (size_t)-1) ? "ok" : "refused");
    return 0;
}

int main(int argc, char **argv) {
    if (argc >= 5 && strcmp(argv[1], "rom") == 0) {
        return rom(argv[2], argv[3], argc - 4, argv + 4);
    }
    if (argc >= 5 && strcmp(argv[1], "romcheck") == 0) {
        return romcheck(argv[2], (size_t)atol(argv[3]), atol(argv[4]));
    }
    if (argc >= 4 && strcmp(argv[1], "dump") == 0) {
        return dump(argv[2], argv[3], argc > 4 && strcmp(argv[4], "plain") == 0);
    }
    if (argc >= 4 && strcmp(argv[1], "run") == 0) {
        return run(argv[2], argv[3], argc > 4 ? (size_t)atoi(argv[4]) : 0);
    }
    fprintf(stderr, "usage: lua_fixed dump SRC OUT [plain] | run CHUNK MODE [SHIFT]"
                    " | rom rom|bf PROBE CHUNK... | romcheck CHUNK CUT FLIP\n");
    return 2;
}
