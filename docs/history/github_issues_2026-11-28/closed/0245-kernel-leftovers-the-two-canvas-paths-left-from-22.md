# #245 — Kernel leftovers: the two canvas paths left from #224's §3.5 (the web canvas, the P4 PPA composite)

- **State:** CLOSED
- **Labels:** area:perf, maturity:idea, build:device
- **Author:** nikola-j
- **Created:** 2026-11-01
- **Updated:** 2026-11-15
- **Closed:** 2026-11-15
- **URL:** https://github.com/moybyte-org/moybyte/issues/245

## Description

Convergence work left over from #224 (Kernel in C, closed 2026-11-01), whose sprint 7 will not run: fewer parallel canvas paths, so a fix lands once. These are refactor-phase items, not kernel sprints.

**Landed:** `runtime/palette.py` (d83203c01) and `runtime/moyhost_gfx.c` (2ca1ffcb4) are deleted.

**What's left:**
- [ ] **Merge `firmware/web_runner/web_canvas.py` with `HostCompositor`** (`runtime/host/host_canvas.py`). First check it is still worth doing given what moved since 2026-10-07. A web build is the check.
- [ ] **Port the P4 PPA composite to C** (`device/p4_canvas.py`, `_composite_paint`). First check it is still worth doing. A board pass on the P4 is the check.

## Comments (2)

### nikola-j — 2026-11-01

Landed on dev (b00c13519). On glass: T-Deck 90/1/0, P4 97/1/0, and moy-spec conformance on the P4 has all 20 core scenes pixel-identical.

- **runtime/palette.py: deleted** (d83203c01). libmoy's `moy_palette_default` is the one MOY64 table; host code reads it through `gfx_binding.moy64()`.
- **runtime/moyhost_gfx.c: deleted** (2ca1ffcb4). The libmoy bridge verbs are one body, the `mg_*` functions in `native/moy_gfx/moy_gfx_kernels.c`, called by both the usermod and the host binding.
- **firmware/web_runner/web_canvas.py: kept.** moy_glass has no plain-buffer compositor; the file is a ~20-line `WebCompositor`. Follow-up: one shared one-buffer compositor with `runtime/host_canvas.HostCompositor`, so host and web take the same path.
- **device/p4_canvas.py's PPA composite into C: not done.** It is a port, not a deletion:
  - **Moves:** `_composite_paint` (the crisp/bilinear/CPU choice and the demote-on-PPA-error), `_blit_game_full`'s rotated branch, `present_frame`/`_patch`/`_blit_patches`/`_paint_frame`, and `blit_strip_async`'s stamp. They go into `moy_present_dsi.c`/`moy_present_rot.c`.
  - **Needs:** a C API into `native/p4/moy_ppa`, and C replacements for the rotated compositor's Python paint-route callback and gates snapshot.
  - **Risks:** the error demotion and the crisp fallback only show on glass, and `present_frame`'s patch arithmetic has no host test.
  - **Gate:** board passes on p4 and guition_p4, plus #58 numbers before and after.

### nikola-j — 2026-11-15

Landed in the refactor sprint's phase 14 (dev 41cad8d16, #258):
- **The web and host compositors are one class:** `runtime/toolkit/one_buffer.py`'s OneBufferCompositor, with the three last-frame verbs. WebCompositor is deleted, and HostCompositor is a thin subclass for a test's ring of buffers.
- **The P4 game composite is one C body** (`native/moy_glass/moy_present_game.c`), called by the kernel's front, by `P4SystemCanvas.blit_game` and by the rotated compositor's paint route. It holds the crisp/bilinear/CPU choice, the fit test and the demotion on a PPA error. `_composite_paint` and `_smooth` are gone from `device/p4_canvas.py`.
- **Narrower scope:** `present_frame`, its patch arithmetic and `blit_strip_async` stay in Python, as the sprint plan's §7 records.

Guarded by `tests/test_one_compositor.py`. Board passes on the P4 and the Guition P4 are green (115/0 and 110/0). A forced PPA error on the Waveshare answers -1 (the CPU fallback).
