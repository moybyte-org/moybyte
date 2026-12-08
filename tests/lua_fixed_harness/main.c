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

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#include "lobject.h"
#include "lstate.h"
#include "lfunc.h"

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

int main(int argc, char **argv) {
    if (argc >= 4 && strcmp(argv[1], "dump") == 0) {
        return dump(argv[2], argv[3], argc > 4 && strcmp(argv[4], "plain") == 0);
    }
    if (argc >= 4 && strcmp(argv[1], "run") == 0) {
        return run(argv[2], argv[3], argc > 4 ? (size_t)atoi(argv[4]) : 0);
    }
    fprintf(stderr, "usage: lua_fixed dump SRC OUT [plain] | run CHUNK MODE [SHIFT]\n");
    return 2;
}
