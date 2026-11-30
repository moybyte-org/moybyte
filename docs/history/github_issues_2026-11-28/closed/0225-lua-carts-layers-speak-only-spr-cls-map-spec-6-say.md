# #225 — Lua carts' layers speak only spr/cls/map; SPEC §6 says a layer takes the full drawing API

- **State:** CLOSED
- **Labels:** maturity:spec, area:carts, build:device
- **Author:** nikola-j
- **Created:** 2026-09-26
- **Updated:** 2026-10-05
- **Closed:** 2026-10-05
- **URL:** https://github.com/moybyte-org/moybyte/issues/225

## Description

## The gap

SPEC.md §6 says a layer takes the full drawing API. In moybyte a Lua cart's layer answers three methods: `spr`, `cls` and `map` (the handle prelude in `runtime/lua_ext.py`, around the `__layer_*` locals). A Lua cart calling `L1:rect(...)`, `L1:line(...)` or `L1:print(...)` fails with `attempt to call a nil value (method 'rect')` on the boards and on the host, while the same cart runs in moy-spec's players. That breaks "one cart, every tier" for Lua carts that draw into layers.

It was exposed on 2026-09-26 when moy-spec 403680a added five `layer_*` conformance scenes (the `draw_layer` clamp) and moybyte re-vendored them (c445df2): `tools/p4_conformance.py` now shows those five Lua scenes red on every board. The clamp and the window copy themselves are verified on glass: Python-cart copies of the five scenes match their goldens byte for byte on the Waveshare P4. Compiled (wasm) carts are unaffected; they draw into layers through libmoy's `target`.

## Direction

Point libmoy's own C drawing at the layer's buffer while a Lua cart draws into it, the shape libmoy's wasm binding already uses (`target(layer)`), instead of growing a Python trampoline per verb. The trampoline route has a known wall: `sspr` and `tline` take more arguments than the Lua-to-Python bridges pass (10 on the boards, 8 on the host).

This is the condition `docs/moycore_direction.md` §3 names under "What would reopen C layers", reached through conformance rather than through a per-frame-hot cart; that section is corrected when this lands.

## Done when

- The five Lua `layer_*` scenes pass `tools/p4_conformance.py` on all four boards and on the host.
- Existing layer carts (Sky Run, Bullet Storm) draw identically, held by their goldens and the on-glass suites.
- The trace vocabulary covers layer drawing before the crossing (`tests/test_semantic_traces.py`, per the moycore rule).

## Comments (1)

### nikola-j — 2026-10-05

Landed on dev in e7711d57. A Lua cart's layer now answers every verb SPEC.md §6 gives it: cls, pix, line, rect/rectb, circ/circb, oval/ovalb, tri/trib, print, spr, sspr, map, tline. It also has its own camera, clip, pal, palt and fillp. Each layer method is the screen's own libmoy verb, with the console's canvas pointed at the layer's buffer for one protected call. That is one body, `native/moycore/moycore_layers.h`, included by `modmoycore.c` (boards, browser) and `runtime/moyhost_lua.c` (host). The `__layer_spr/cls/map` trampolines are gone, so `sspr`/`tline` no longer hit the bridge's argument cap.

Verified: `tools/p4_conformance.py`, all 20 core scenes pixel-identical (the five `layer_*` included) on T-Deck, Waveshare P4, Guition S3 and Guition P4. The host lane is `tests/test_lua_layers.py`. On-glass suites green on all four boards, and preflight green. `docs/moycore_direction.md` §3 is corrected in place.
