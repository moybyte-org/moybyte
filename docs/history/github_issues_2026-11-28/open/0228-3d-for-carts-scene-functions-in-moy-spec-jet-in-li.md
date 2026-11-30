# #228 — 3D for carts: scene functions in moy-spec (Jet in libmoy), then a model and level editor

- **State:** OPEN
- **Labels:** maturity:idea, area:carts, area:editor
- **Author:** nikola-j
- **Created:** 2026-09-30
- **Updated:** 2026-09-30
- **URL:** https://github.com/moybyte-org/moybyte/issues/228

## Description

**Where 3D stands:**
- #167 shipped the drawing pieces a cart builds software 3D from: `tri`, `sspr`, `rect_batch` and `spans`. The raycaster demo uses them.
- #44 (2026-06) declined TGX, a true-colour, LGPL engine, and parked a Voxatron-style voxel renderer as a stretch.
- The compiled tier runs Jet carts (the teapot, ESP 88) at 1.4–1.9× native time per core (#158).

**The idea:** a small set of 3D functions in moy-spec, implemented in libmoy by Jet (MIT, tuned for the S3 and P4). A cart sets up meshes, materials, lights and a camera, and draws a scene into its frame. Then:
- every host gets 3D: the boards, the desktop player and the browser player;
- Lua carts get it too, not only compiled ones;
- it runs at native speed with the sandbox intact, because the engine ships signed with the console.

**Then editors, on the desk** (a mouse, or the P4s' big touch screens):
- a picoCAD-style model editor: low-poly, extrude faces, textures painted in the sprite editor;
- a level editor grown from the map editor: a grid, heights, placed objects;
- the game code in Lua, as now.

Precedents: picoCAD, RPG in a Box, and TIC-80's textured triangle.

**To decide first:**
- **Colour model.** #44 turned down a true-colour engine for this console, and Jet shades in RGB565. A 3D frame either quantises to the cart's palette or is a direct-colour surface, as `blit565` already is.
- **Jet or TinyGL.** Jet is C++17 and built for these chips. TinyGL is C99 like libmoy, but generic and one call per vertex. The spec's functions stay engine-neutral either way. A native teapot on each, on the T-Deck, settles the speed question.
- **Determinism.** Conformance holds every host to identical frames, but float math rounds differently on x86, Xtensa, RISC-V and wasm. So either a fixed-point path, or 3D goldens that allow a tolerance.
- **Assets.** Meshes and levels in the `.moy` cart are a spec decision, and a permanent one.
- **Scope.** Hard limits from the start: low poly, grid snapping, a fixed texture size.

Related: #227 (native carts, the other route to native speed), #167, #44, #158.
