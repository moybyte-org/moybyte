// moycore_sandbox.h -- the Lua tier's one sandbox, which a Lua service's
// state opens with and a cart's run before libmoy's cart layer (moy_lua_open,
// whose own agrees with it): base, coroutine, table, string and math, and
// SPEC.md 4.1's banned names nil.
//
// It is a file of its own, not moycore_lua.c's, because a services-only build
// (board.toml's `part = "services"` on its moycore take, micropython.cmake)
// compiles the service path without the cart runtime, and the service path
// must not reach libmoy's moy.h through moycore_lua.h.

#ifndef MOYCORE_SANDBOX_H
#define MOYCORE_SANDBOX_H

#include "lua.h"

void moycore_lua_sandbox(lua_State *L);

#endif
