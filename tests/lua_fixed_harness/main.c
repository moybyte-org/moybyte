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
//                              of its own after the earlier CHUNKs' images,
//                              both then made read-only; a state made with
//                              the images (MODE "rom"; "bf": none, each chunk
//                              loaded in place as `run` does; the others are
//                              rom()'s), each chunk loaded and run in order,
//                              then PROBE's source: prints which images are
//                              held (one digit a chunk), the heap's bytes
//                              after the loads and the global `ans`
//   lua_fixed romcheck CHUNK CUT FLIP
//                              CHUNK's image size measured from its first CUT
//                              bytes (0: all), then built and checked with
//                              byte FLIP of it flipped (-1: none)

#define _DEFAULT_SOURCE             // mmap's MAP_ANONYMOUS under -std=c11
#include <stdbool.h>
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

static int write_mem(void *ud, size_t off, const void *p, size_t n) {
    memcpy((char *)ud + off, p, n);
    return 0;
}

// The bytes of the file at `path` in read-only pages that stay.
static const char *load_bytes(const char *path, size_t *n) {
    FILE *f = fopen(path, "rb");
    if (f == NULL) {
        return NULL;
    }
    fseek(f, 0, SEEK_END);
    *n = (size_t)ftell(f);
    fseek(f, 0, SEEK_SET);
    char *buf = pages(*n);
    size_t got = fread(buf, 1, *n, f);
    fclose(f);
    if (got != *n) {
        return NULL;
    }
    mprotect(buf, page_up(*n), PROT_READ);
    return buf;
}

typedef struct {
    const char *p;
    size_t n, at;
} mem_src_t;

static int read_mem(void *ud, void *buf, size_t n) {
    mem_src_t *m = ud;
    if (n > m->n - m->at) {
        return 1;
    }
    memcpy(buf, m->p + m->at, n);
    m->at += n;
    return 0;
}

// The image of the `n`-byte chunk at `buf` built after `after[0..nafter)`,
// measured from its first `cut` bytes (0: all) through a reader, into `at`
// (pages of `room` bytes, NULL: new ones), byte `flip` then flipped (-1:
// none), and made read-only; NULL for none. `*size` is its pages' bytes.
static char *build_image(const char *buf, size_t n, size_t cut, long flip,
                         const void *const *after, int nafter, char *at, size_t *room) {
    mem_src_t m = { buf, cut ? cut : n, 0 };
    size_t size = lua_romsize(read_mem, &m, cut ? cut : n, after, nafter);
    if (size == 0) {
        return NULL;
    }
    if (at == NULL) {
        *room = page_up(size);
        at = pages(*room);
    } else if (size > *room) {
        return NULL;
    }
    mprotect(at, *room, PROT_READ | PROT_WRITE);
    memset(at, 0xff, *room);                // as erased flash
    int rc = lua_rombuild(buf, n, at, size, after, nafter, write_mem, at);
    if (rc == LUA_OK && flip >= 0 && (size_t)flip < size) {
        at[flip] ^= 0x10;
    }
    mprotect(at, *room, PROT_READ);
    return rc == LUA_OK ? at : NULL;
}

// MODE: "rom", each chunk's image built after the earlier ones' and the
// state made with them all; "alone", each built by itself; "bf", none.
// "missing", "moved" and "rewritten" build them as "rom" does, then take
// the FIRST image away (its pages unmapped), build it again at another
// address, or build the LAST chunk named into its pages, and make the state
// with what is left; that last chunk is then not run as itself.
static int rom(const char *mode, const char *probe, int count, char **paths) {
    const void *imgs[8] = { 0 };
    const char *bufs[8];
    size_t lens[8], rooms[8];
    int built = 0, use = 0, run = count;
    bool after = strcmp(mode, "alone") != 0 && strcmp(mode, "bf") != 0;
    if (strcmp(mode, "rewritten") == 0) {
        run = count - 1;
    }
    for (int i = 0; i < run && i < 8; i++) {
        bufs[i] = load_bytes(paths[i], &lens[i]);
        imgs[i] = NULL;
        if (bufs[i] != NULL && strcmp(mode, "bf") != 0) {
            imgs[i] = build_image(bufs[i], lens[i], 0, -1, after ? imgs : NULL,
                                  after ? built : 0, NULL, &rooms[i]);
        }
        if (imgs[i] == NULL || lua_romcheck(imgs[i], (size_t)-1) == 0) {
            if (strcmp(mode, "bf") != 0) {
                printf("no image %s\n", paths[i]);
            }
            imgs[i] = NULL;
        } else if (after) {
            built = i + 1;
        }
    }
    if (strcmp(mode, "missing") == 0 && imgs[0] != NULL) {
        munmap((void *)imgs[0], rooms[0]);
        imgs[0] = NULL;
    } else if (strcmp(mode, "moved") == 0 && imgs[0] != NULL) {
        size_t room;
        const void *old = imgs[0];
        imgs[0] = build_image(bufs[0], lens[0], 0, -1, NULL, 0, NULL, &room);
        munmap((void *)old, rooms[0]);      // where it was is gone
        rooms[0] = room;
    } else if (strcmp(mode, "rewritten") == 0 && imgs[0] != NULL) {
        size_t n2;
        const char *b2 = load_bytes(paths[count - 1], &n2);
        imgs[0] = build_image(b2, n2, 0, -1, NULL, 0, (char *)imgs[0], &rooms[0]);
        bufs[0] = b2;
        lens[0] = n2;
    }
    const void *held[8];
    for (int i = 0; i < run && i < 8; i++) {
        if (imgs[i] != NULL) {
            held[use++] = imgs[i];
        }
    }
    s_live = 0;
    lua_State *L = lua_newstaterom(counted, NULL, held, use);
    luaL_openlibs(L);
    char which[17] = { 0 };
    for (int i = 0; i < run && i < 8; i++) {
        int rc;
        if (imgs[i] != NULL && lua_romheld(L, imgs[i])) {
            which[i] = '1';
            rc = lua_loadrom(L, imgs[i]);
        } else {
            which[i] = '0';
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
    size_t loaded = s_live;
    if (luaL_dofile(L, probe) != LUA_OK) {
        printf("error %s\n", lua_tostring(L, -1));
        lua_close(L);
        return 0;
    }
    lua_getglobal(L, "ans");
    printf("held %s\nheap %zu\nans %s\n", which, loaded, lua_tostring(L, -1));
    lua_close(L);
    return 0;
}

static int romcheck(const char *path, size_t cut, long flip) {
    size_t n, room;
    const char *buf = load_bytes(path, &n);
    if (buf == NULL) {
        return 1;
    }
    const void *img = build_image(buf, n, cut, flip, NULL, 0, NULL, &room);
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
