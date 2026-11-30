# #214 — Lua carts cannot call scene()/actors() — the bindings marshal scalars only

- **State:** CLOSED
- **Labels:** maturity:spec, area:carts, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-09-01
- **Updated:** 2026-09-18
- **Closed:** 2026-09-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/214

## Description

A Lua cart cannot read its own scene. `scene()` / `actors()` and the rest of the
`#85`/`#109` placement API are Python-only in practice, so the fourth asset type is
unavailable to half the carts — and to both halves of any Python/Lua twin pair.

## What actually happens

`scene()` arrives in Lua as **nil**. Verified against the real host binding:
`ipairs(scene())` raises `bad argument #1 to 'ipairs' (value expected)`.

The cause is that every binding marshals **scalars only**:

- Host: `runtime/lua_binding.py::_dispatch` coerces with `out[0] = int(r)`.
- Device/moycore: `native/moycore/modmoycore.c` `push_mp_to_lua` accepts
  None/bool/int/float/str/tuple and otherwise raises
  *"console api returned an unsupported value (objects stay python-side; use the glue handles)"*.

A scene row is an object with `.tag` / `.tile` / `.x` / `.y` / `.flip` / `.flags`, so it
has nowhere to go. The object-valued verbs that *do* work — `make_layer` / `draw_layer` /
`image` / `Image` — ride `install_handles` + `PRELUDE_HANDLES` in `runtime/lua_ext.py`.
There is no scene equivalent.

## Why it matters

- `docs/moy_cart_api.md` states that **every call in the document is valid verbatim in
  both languages**. For `scene()` / `actors()` / `touching()` / `move_actor()` /
  `remove_actor()` / `draw_scene()` that is currently untrue, and the doc should either
  gain a carve-out or the gap should close.
- It blocks concrete migrations. `sakura.moy` / `sakura_lua.moy` carry `EMIT`, a
  128-entry petal-spawn table generated from `bg.moyimg` by a **host** tool and pasted
  into source. A kid can repaint the tree in Paint today and the petals still shed from
  where the old canopy was, with no on-device way to regenerate it. The fix is a
  `scenes/*.moyscene`, and it cannot be applied because the twins must make identical
  calls (`tests/test_lua_sakura_parity.py` compares them draw-for-draw over 600 frames)
  and the Lua half cannot make this one.
- More generally: the Blocks ladder compiles to Actors calls, so "graduate to code" lands
  a kid on an API their Lua cart cannot use.

## Not a fix

Stubbing `scene` in `experiments/lua_bridge/host_parity.py` makes
`test_lua_sakura_parity.py` green **while shipping a cart that breaks on every console** —
that harness fakes the API by design. Any fix has to go through the real glue.

## Shape of the work

1. Host: a scene handle in `runtime/lua_ext.py` alongside the existing layer/image
   handles, plus its `PRELUDE_HANDLES` entry. Testable host-only.
2. Device: the matching `push_mp_to_lua` path (or a handle id) in
   `native/moycore/modmoycore.c`.
3. Decide the Lua surface: rows as tables (`a.tag`, `a.x`) is the obvious shape and keeps
   the doc's "valid verbatim" promise; `actors(tag)` returning a sequence needs to behave
   under `ipairs`.
4. Then migrate `EMIT` in both sakura twins and re-prove parity.

Found while migrating hardcoded cart content into assets (the seed-cart art pass,
2026-09-01). Umbrella: #95.

## Comments (1)

### nikola-j — 2026-09-18

Fixed on `dev` (`a1d0c43`). Lua carts read their own scene.

The shape is the one the body pointed at — `install_handles` + `PRELUDE_HANDLES` in `runtime/lua_ext.py` — but the rows do not cross the boundary one object at a time: `scene()`/`load_scene()`/`actors()` answer with ONE ENCODED STRING that the Lua prelude decodes into plain tables carrying a handle. `actors()`/`touching()`/`move_actor()`/`remove_actor()` are then pure Lua over that table at zero upcalls a frame; `draw_scene()` — the only verb that reads the actors back Python-side — pushes down what actually changed first. Six upcalls a row against a few hundred rows was the alternative.

`docs/moy_cart_api.md`'s "valid verbatim in both languages" claim is true again, and the sakura twins shed their generated `EMIT` table.

Guards: `tests/test_lua_placement.py`, `tests/test_lua_sakura_parity.py`, `tests/test_moycore_glue.py`, `tests/test_moycore_loop.py`.
