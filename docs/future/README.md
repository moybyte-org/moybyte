# Future work

Designs Moybyte means to build that are not scheduled yet (owner,
2026-12-05). A design here is neither what IS (the live docs under `docs/`)
nor history (`docs/history/`): each names the issue that tracks it, and moves
back under `docs/` when its work starts.

| design | what | issue |
|---|---|---|
| `engine3d_2026-10.md` | a second, 3D engine under the one console, with a 3D editor on the device: model a thing, place it on a map, one renderer for the game and the editor (DRAFT rev 4: its performance case did not stand as written, §13) | #228 |
| `world2d_2026-12.md` | the 2D event world a cart opts into (actors in C, handlers and polls, deterministic for lockstep), the first slice of the 3D engine's layer 3, and game menus and inventories on the UI tree | #461 |

When the 3D engine starts, its phase 0b (a reference racer measured on glass)
comes first and re-measures from the builds of that day: the draft's §4
estimates are from 2026-09/10 measurements, before the native-code, memory and
loop work of 2026-12.
