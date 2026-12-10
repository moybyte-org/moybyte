// A Lua script's chunk for the code area (tools/lua_sign.py builds and runs
// this): compiled by this tree's VM (native/moy_lua/lua) and dumped stripped
// and aligned (LUA_DUMP_FIXED), the format moy_code_put_file commits and the
// boards' loader runs in place (native/moy_store/code_area.md section 5).
//
//   lua_dump SRC OUT
#include <stdio.h>

#include "lauxlib.h"
#include "lua.h"
#include "lualib.h"

static int writer(lua_State *L, const void *p, size_t n, void *ud) {
    (void)L;
    return fwrite(p, 1, n, (FILE *)ud) != n;
}

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: lua_dump SRC OUT\n");
        return 2;
    }
    lua_State *L = luaL_newstate();
    if (luaL_loadfile(L, argv[1]) != LUA_OK) {
        fprintf(stderr, "%s\n", lua_tostring(L, -1));
        lua_close(L);
        return 1;
    }
    FILE *f = fopen(argv[2], "wb");
    int rc = f == NULL || lua_dump(L, writer, f, LUA_DUMP_FIXED) != 0;
    if (f != NULL && fclose(f) != 0) {
        rc = 1;
    }
    lua_close(L);
    return rc;
}
