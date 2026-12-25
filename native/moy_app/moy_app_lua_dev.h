// The device objects of a Lua program (moybyte.mic, moybyte.lora, ...): thin
// faces over the kernel's handles (native/moy_kernel/moy_dev.h), each call the
// Python object's name, arguments and answer (docs/api_reference.md, Device
// objects). moy_app_lua.c opens them with the state's other names.
//
// THE CALLS are native/os_calls.json's `devices` (moy_app_lua_dev_rows.h): one
// dispatcher serves a call that is a word or two on the handle, and a function
// here each that is more. THE HANDLE is opened by the object's first call and
// kept until its close; what the process holds ends with it. WHAT IT COSTS: a
// run whose grant holds the permission of a device the board has gets a
// metatable on its `moybyte`, which makes each object at its first read; any
// other run holds no byte more, and reads nil.
//
// AN ANSWER is Python's, `true` where Python answers None, bytes as a string
// where Python fills a buffer (the call takes how many); a refusal nil and
// its code's name.

#ifndef MOY_APP_LUA_DEV_H
#define MOY_APP_LUA_DEV_H

#include <stddef.h>
#include <stdint.h>

#include "lua.h"

// The objects the device permissions `devs` (MOY_DEV_P_*) hold, put into the
// state's `moybyte` table.
void moy_app_lua_dev_open(lua_State *L, uint32_t devs);

// moy_app_lua.c's half: one moybyte.dev_* row called with what it takes of a
// handle (> 0), bytes `d`, a cfg and a capacity (> 0), in that order: its
// answer, the bytes at *ans, which a userdata left on the stack's top holds.
int32_t moy_app_lua_dev(lua_State *L, int row, int32_t h, const void *d, size_t n,
                        const void *cfg, size_t cn, int32_t cap, const uint8_t **ans);
// Refusal `r` pushed as nil and its code's name: 2.
int moy_app_lua_refuse(lua_State *L, int32_t r);

#endif // MOY_APP_LUA_DEV_H
