// moycore_world: a Lua cart's 2D event world (native/moy_world/moy_world.h),
// for a cart that requires the extension "moybyte.world". What the cart sees
// is docs/moy_cart_api.md's "The event world", call for call as in Python
// (native/moy_world/modmoy_world.c with runtime/run/world2d.py): `on`,
// `spawn`, `stage` and `world`, and the world's own `touching`, `move_actor`,
// `remove_actor`, `load_scene` and `draw_scene`. All of it is C here, so a
// frame makes no crossing into Python.
//
// AN ACTOR IS A LIGHT USERDATA whose address is the core's handle: a value,
// so a spawn allocates nothing and `==` compares actors. The type's one
// metatable is the actors'. Every other light userdata of a run is an upvalue
// of a C function, which no cart can read (a run has no debug library), but
// for a loop's state, which this file checks wherever it takes one back.
//
// Compiled in a build that takes moy_world (MOYCORE_WORLD, its fragments'
// define); elsewhere moycore_world_open refuses.

#ifndef MOYCORE_WORLD_H
#define MOYCORE_WORLD_H

#include <stddef.h>
#include <stdint.h>

#include "lua.h"
#include "moy_world.h"

typedef struct moycore_world moycore_world_t;

// The current run's world opened in its VM, once the run's preludes have run
// (it captures `load_scene`) and before its cart does. NULL and why in `err`.
moycore_world_t *moycore_world_open(lua_State *L, const moy_world_cfg_t *cfg, char *err, size_t n);
// Given back once the VM has closed (NULL: nothing).
void moycore_world_close(moycore_world_t *t);

// The two halves of the world's tick, around the cart's _update: the tick's
// start, then the presses, the step and the handlers. 0, or -1 with the
// cart's error.
void moycore_world_begin(moycore_world_t *t, float dt);
int moycore_world_step(moycore_world_t *t, char *err, size_t n);

// The world's digest with its actors' own fields (moy_world_digest), as
// moy_world.digest answers it for a Python run.
uint32_t moycore_world_digest(moycore_world_t *t);

#endif // MOYCORE_WORLD_H
