# #248 — Guition P4: popover close reads 67 ms after a fresh boot, 36 ms deep in a session; the gc heap never gives an area back

- **State:** OPEN
- **Labels:** area:perf, maturity:idea, area:p4, build:device
- **Author:** nikola-j
- **Created:** 2026-11-02
- **Updated:** 2026-11-04
- **URL:** https://github.com/moybyte-org/moybyte/issues/248

## Description

Found by the refactor's A/B (dev 3074c9afb vs c0ef716de, 2026-11-02). Neither is from the refactor.

**1. Popover close on the Guition P4 has two steady states.**
- A fresh boot reads 66–68 ms on both dev 3074c9afb and the candidate (`p4_bench --popovers`).
- The end of a long `shell_bench --gate` session reads 36–37 ms.
- In the 67 ms state the close costs two full 1280×800 rotates (~45 ms each, `rotate_stats`), and `comp.flush` blocks for ~52 ms; the damage is the whole content rect (0, 40, 1280, 760). The bounce pipeline shows no stalls.
- **Open:** what the RotatedCompositor does differently in the two states.

**2. The gc heap grows by doubling (1 → 2 → 4 MB) and never gives an area back.**
- c0ef716de removed the session's big transient allocations: Paint's two dead 614 KB drawing copies, and the whole-drawing decode on open. The no-room paths for the pause/scrim snapshot and the hold layer now degrade to whole repaints instead of retrying every frame, which was the long-session wedge.
- Even so, a big transient allocation late in a session can still double the heap to 8 MB and starve PSRAM.
- **Open:** returning areas, or capping growth, engine-side.

Evidence and run data: /tmp/ab and /tmp/fx on the dev machine (A/B reports, gates 1–3).

## Comments (1)

### nikola-j — 2026-11-04

Related (S3 side, 44abd5a98): a heap trace showed the split gc heap growing by the whole heap, 1 MB, and survivors keeping it for the session. The S3s now cap one growth at 512 KB (`tools/patch_gc_grow_step.py`, `MOYBYTE_GC_GROW_MAX`); the P4s decline the patch in writing. The P4's never-give-back remains this issue's.
