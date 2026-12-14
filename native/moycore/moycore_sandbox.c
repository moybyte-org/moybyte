// moycore_sandbox.c -- the Lua tier's one sandbox (moycore_sandbox.h).

#include "moycore_sandbox.h"

#include "lauxlib.h"
#include "lualib.h"

static const char *const SANDBOX_BANNED[] = {
    "load", "loadstring", "dofile", "loadfile", "require", "collectgarbage",
    "io", "os", "debug", "package", NULL
};

void moycore_lua_sandbox(lua_State *L)
{
    static const luaL_Reg libs[] = {
        { LUA_GNAME, luaopen_base }, { LUA_COLIBNAME, luaopen_coroutine },
        { LUA_TABLIBNAME, luaopen_table }, { LUA_STRLIBNAME, luaopen_string },
        { LUA_MATHLIBNAME, luaopen_math }, { NULL, NULL },
    };
    for (const luaL_Reg *v = libs; v->name; v++) {
        luaL_requiref(L, v->name, v->func, 1);
        lua_pop(L, 1);
    }
    for (const char *const *b = SANDBOX_BANNED; *b; b++) {
        lua_pushnil(L);
        lua_setglobal(L, *b);
    }
}
