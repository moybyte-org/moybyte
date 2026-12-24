# moy_world: the 2D event world

The world of a cart that requires the extension `moybyte.world`: actors of
declared kinds, a step in whole numbers, and events the cart's handlers hear.
The cart's side is `docs/moy_cart_api.md`, "The event world"; the design and
its phases are `docs/future/world2d_2026-12.md` (#461).

| file | is |
|---|---|
| `moy_world.h`, `moy_world.c` | the core: one context a run, no statics, no VM |
| `modmoy_world.c` | the module `moy_world`, a Python run's face |
| `native/moycore/moycore_world.c` | a Lua run's face, compiled in a build that takes this module (`MOYCORE_WORLD`) |
| `native/moycore/moycore_world_wasm.h` | a compiled run's face: the imports of the module `moybyte.world` and the events' export |
| `face.json` | the C structs of the host's face (`runtime/host/moy_world.py`, by ctypes) |
| `micropython.cmake`, `micropython.mk` | the board and unix builds' twins |

`runtime/run/world2d.py` is what a Python cart sees over the module, and the
Player opens it (`runtime/run/player.py`). `tests/moy_world_harness/` runs the
core with no VM at all.

## Rules the code fixes

- **An actor is a value**: a slot and its generation in 19 bits, which is what
  an immediate object holds under the consoles' object model. The slot takes
  the bits the cap needs and the generation the rest, so a run spawns about
  half a million actors in all, whatever its cap, and then `spawn` is an
  error. A slot whose generations are spent is retired, never reused.
- **Python's actor** is an immediate object past `None`, `False` and `True`
  (`tools/patch_actor_value.py`, one lookup in `mp_obj_get_type`). It names no
  world: the module's functions act on the run's (`use`), which the Player
  sets before each tick, draw and callback of the run.
- **Units** are 1/256 pixel in an int32; a script's number is rounded half
  away from zero as it is written. Velocity is pixels a second, its remainder
  carried, so a second's distance is one distance at 30 and at 60 ticks.
  Gravity is taken at the tick's middle, so a jump is one height at both.
  Time is counted in 60ths of a second.
- **The step**: starts, timers, each actor's motion in slot order (x then y,
  8 pixels at most between two looks at the map) with what it landed on or
  bumped, who left, contacts begun and ended, presses, and the messages sent
  the tick before. The queue
  is filled in that order and then drained; the first event past its cap and
  the rest of the tick's are dropped, and counted.
- **Contacts** go through a wrapped grid of 32 x 16 buckets of 16 pixels, a
  constant size whatever the level's; only kinds some handler is for are in
  it. The queries (`touching`, `nearest`, `within`, `each`, `count`) go over
  the slots.
- **A solid actor** pushes the characters in its way as far as they go, and
  stops where they stop; it carries what stands on it. A character that is not
  solid is stopped by it.
- **The digest** covers all of this that a later tick can depend on, and the
  face adds the actors' own fields. It is the desync check's
  (`docs/netplay_v1.md`).

- **Lua's actor** is a light userdata, whose type has one metatable: the
  actors'. The run's other light userdata are upvalues, which no cart can
  read, and a loop's state, which is checked where it comes back.

## What it costs

Nothing until a cart that requires the extension runs. `moy_world_new` then
makes one block in PSRAM for the run, which `moy_world_free` gives back at its
end. The fields the step walks are arrays at its front, and stay in PSRAM:
measured on an S3 and a P4, internal SRAM buys too little of a full world's
tick for their 6 KB. A run's own
fields are lists on its VM's heap, made as the kinds are, and a Lua run has a
small block of its own beside them in PSRAM, a compiled run one with
its number for each handler. Nothing is allocated
in play: not by the step, a spawn, a loop over actors or a handler's call.
`moy_world.stats(world)` gives a world's bytes.
