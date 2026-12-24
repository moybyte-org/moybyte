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

// The current run's world opened. `L` is a Lua run's VM, its preludes run (the
// world captures `load_scene`) and its cart not; NULL for a compiled run, whose
// module is not open yet (moycore_world_wasm.h). NULL and why in `err`.
moycore_world_t *moycore_world_open(lua_State *L, const moy_world_cfg_t *cfg, char *err, size_t n);
// Given back once the VM has closed (NULL: nothing).
void moycore_world_close(moycore_world_t *t);

// The two halves of the world's tick, around the cart's _update: the tick's
// start, then a Lua run's presses, step and handlers. 0, or -1 with the
// cart's error.
void moycore_world_begin(moycore_world_t *t, float dt);
int moycore_world_step(moycore_world_t *t, char *err, size_t n);

// The world's digest with a Lua run's actors' own fields (moy_world_digest),
// as moy_world.digest answers it for a Python run.
uint32_t moycore_world_digest(moycore_world_t *t);

#if MOYCORE_WORLD

#include "moy.h"

// What both kinds of run use of it.
#define MOYCORE_WORLD_LOOPS 8   // a Lua cart's loops at once with no garbage
#define MOYCORE_WORLD_ROWS 64   // tiles drawn between two looks at the canvas

typedef struct {
    moy_walk_t k;
    bool used;
} moycore_loop_t;

struct moycore_world {
    moy_world_t *w;
    uint32_t presses;           // the buttons some handler is for
    uint32_t dropped;
    bool log, boxes;
    moy_world_call_t call;
    int16_t rows[MOYCORE_WORLD_ROWS * 4];
    uint8_t *turned;            // a turned picture's pixels, made when one is drawn
    int room;
    lua_State *L;
    int refs;                   // the registry's table: moycore_world.c's R_*
    moycore_loop_t loops[MOYCORE_WORLD_LOOPS];
    int32_t ids[];              // a compiled run's: its number for each handler
};

// The presses taken and the step made, moy_world_next's calls then the
// caller's to make: 0, or -1 (moy_world_error says why).
int moycore_world_go(moycore_world_t *t);
// The tick's calls are made: the first tick that dropped events is said.
void moycore_world_told(moycore_world_t *t);
// "Moybyte world: `what`" on the serial line (on the host, stdout).
void moycore_world_say(const char *what);
// draw_scene, on `to`.
void moycore_world_draw(moycore_world_t *t, moy_canvas *to);

#endif

#endif // MOYCORE_WORLD_H
