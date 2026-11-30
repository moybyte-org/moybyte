# #204 — P4 crisp pixel upscale: the PPA is bilinear-only -- CRISP PIXELS toggle over a banded SRAM composite (moy_ppa.blit_crisp)

- **State:** CLOSED
- **Labels:** area:perf, status:pending-decision, area:p4, maturity:device
- **Author:** nikola-j
- **Created:** 2026-08-19
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/204

## Description

The P4's game composite runs on the PPA SRM engine, whose scaler is **fixed
bilinear in silicon** — ESP-IDF exposes no nearest/point mode and no flag —
so pixel-art carts (every p8 port, most of the roster) composite visibly
smeared at scale 2/5. This issue records why the obvious fixes don't work,
the measurements that found the one that does, and what shipped.

## Refuted first (so nobody re-walks them)

All on this board, fresh-boot control included (2026-08-19/20):

| variant | scale-2 composite |
|---|---|
| `blit565_scale` original (warm) | 12,898 µs |
| original (fresh boot, control) | 12,871 µs |
| `mg_fill_run` rewrite | 13,685 µs |
| hand-written 32-bit fast path | 13,694 µs |

- **Optimizing the CPU expansion loop is dead.** Two independent rewrites both
  measured ~6% *slower* with a 0.2%-stable control; GCC at -O3 already wins.
  The pre-toggle CPU-crisp A/B on real carts measured 60→37 and 63→40–45 fps.
- **GDMA for the row-duplication share only** caps at 26% of the cost.
- **A core-1 worker adds nothing**: both cores share one PSRAM bus.

## The decomposition that found the lever (on-glass probes, 2026-08-20)

| measurement | µs | meaning |
|---|---|---|
| PSRAM src → PSRAM dst (the old crisp path) | 12,869 | baseline |
| PSRAM src → internal-SRAM band | 7,708 | **write-allocate stalls on the PSRAM dest cost ~5.2 ms** (the `ppa_fill` mechanism) |
| SRAM src → SRAM band | 6,125 | source reads only ~1.6 ms; ~6.1 ms is the kernel's CPU floor |
| PPA 1:1 band ship SRAM→PSRAM | ~784/band (~98 MB/s) | overlappable DMA, byte-exact |
| Python-driven band pipeline | 12,806 | defeated by moy_ppa's **whole-1.2MB C2M writeback per submit** (623 µs each) — needs a C body with band-scoped dest views |

A fully SRAM-resident source (153.6 KB) does NOT fit the internal pool beside
the bounce bands — `MemoryError` on the running console.

## What shipped

- **`moy_ppa.blit_crisp(dst, dw, dh, dx, dy, src, sw, sh, scale, defer)`** —
  nearest-neighbour banded composite: expand band *i* on the CPU (via the ONE
  `mg_blit565_scale` kernel — the moy_gfx header is included, no transcribed
  twin) into a 64 KB internal-SRAM bounce band while band *i−1*'s 1:1 PPA DMA
  ships to the framebuffer; each ship's out-picture is the **band-scoped**
  strip so the driver's invalidate/writeback is per-band, not per-frame.
  Honors the `defer`/`present_pending` fence contract like `blit_async`.
  Bands are allocated lazily on first use and freed by `crisp_release()` when
  the toggle goes off — internal SRAM is the Lua allocator's preferred pool,
  so a mode nobody enabled must not tax it. Any refusal returns False and the
  caller falls back to the CPU kernel (same pixels, slower).
- **Settings → CRISP PIXELS** (default OFF = the shipped smooth behavior),
  capability-gated on `sys_canvas.set_crisp_scale` so every other tier keeps
  its frozen Settings pixels (goldens verified untouched); persisted as
  `crisp_pixels` in system.json; serial A/B via the P4 dev-channel extra
  **`crisp 0|1`** (non-persisting).

## Shipped numbers (on glass, this image)

| path | composite µs (scale 2) | scale 5 (128×120 view) | Brick Siege |
|---|---|---|---|
| PPA smooth (bilinear) | 5,310 | — | 62 fps |
| **blit_crisp** | **9,353** (fenced; 9,545 defer+sync) | **8,582** | **54 fps** (min 51) |
| CPU crisp (fallback / old cost) | 12,794 | 11,016 | ~37–45 fps (prior session) |

Output is byte-exact vs the CPU kernel (sampled signature MATCH at both
scales), the smooth control returned to 62 fps after the A/B, and
`tests/test_p4_on_glass.py` passed 25/25 on the image. Most of the roster has
the headroom to hold 60 crisp; the heaviest cart pays ~8 fps instead of ~20.

## Open, if crisp ever wants to be default

- Bigger bands (fewer submits/msyncs) — trades against the Lua SRAM pool.
- Skip the strip C2M writeback on quiet game frames (nothing CPU-dirty there).
- 2D-DMA row duplication (CPU would only expand once per source row; ~3 ms
  theoretical floor).
- The default is an owner call: smooth-60 vs crisp-54 on the heaviest cart.

## Comments (2)

### nikola-j — 2026-08-20

Shipped on dev as b451564 (moy_ppa.blit_crisp + Settings -> CRISP PIXELS + serial `crisp 0|1`). On-glass on this image: composite 9,353us crisp vs 5,310 smooth vs 12,794 CPU-fallback; byte-exact at scale 2 and 5; Brick Siege 62 smooth / 54 crisp / 62 control; tests/test_p4_on_glass.py 25/25. Open here: the default (smooth vs crisp) is the owner's on-glass call, plus the ranked levers in the body if crisp ever needs to reach 60 on the heaviest carts.

### nikola-j — 2026-10-03

Closing. The feature is in:
- `moy_ppa.blit_crisp`, the banded SRAM composite, in `native/p4/moy_ppa/modmoy_ppa.c` (b4515640).
- `set_crisp_scale` in `device/p4_canvas.py`, and the CRISP PIXELS toggle in Settings (`runtime/settings_layer.py`, `console_settings.set_crisp_pixels`). The toggle is capability-gated and ships OFF by default.
- Pinned by `tests/test_crisp_pixels.py`.

CLAUDE.md keeps this issue as the home for the crisp-composite numbers. New measurements still go here as comments, the way they do on the closed #67 and #202.

---
_Generated by [Claude Code](https://claude.ai/code)_
