# #190 — Flush-bounce scale fold: the small-canvas composite synthesized inside the T-Deck's bounce bands

- **State:** CLOSED
- **Labels:** area:perf, maturity:device
- **Author:** nikola-j
- **Created:** 2026-08-11
- **Updated:** 2026-09-02
- **Closed:** 2026-08-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/190

## Description

The #188 tail's ranked S3 lever, built 2026-08-11 (branch \`dev\`). A small-canvas game frame (celeste) paid the composite twice: \`blit_game\` wrote bezels + a 2× \`blit565_scale\` into the root fb (~7ms of PSRAM→PSRAM traffic), and the SRAM-bounce flush then memcpy'd that same root back OUT of PSRAM band by band. The fold deletes the first pass: \`blit_game\` snapshots the (view-cropped) game frame into a flush-private scratch (~0.3ms, and the crop path already paid it) and ARMS the fold; the bounce pump then SYNTHESIZES each band — \`fill\` black + one dest-clipped \`blit565_scale\` straight into the internal bounce slot. The root fb is never written or read on a quiet game frame, and the bounce's PSRAM reads drop to a quarter (the 128px scratch vs the 320px root).

**The overlay escape hatch:** anything that paints the root ABOVE the game (toast/notice/loading toast, a visible cursor) disarms via \`comp.disarm_scale_fold()\`, which performs the skipped composite into the current back buffer — those frames cost exactly what every frame cost before. The hook sits in the shared frame walk (one compare per post-composite layer; the probe is None on host/P4/web). A \`fold_fence\` (normally a two-compare no-op) keeps the next frame's scratch rewrite off bands a stalled DMA hasn't fed. One-shot latch per flush; \`skip_flush\`/non-bounce paths clear or composite defensively.

**Verified without glass** (the fold is T-Deck-only — the P4's DPI scan-out has no per-frame flush): \`tests/test_flush_fold.py\` runs the REAL \`moy_compositor\` + REAL kernels on the unix-port MicroPython build (fake bus with instant-DMA completion, fake \`moy_alloc\`/\`machine\`/\`lcd_bus\`) — folded bands reassemble **byte-identical** to the reference composite across four geometries (celeste's 128×120 view @2×, 128×128 @1× all-four-bezels, 160×120 @2× no-bezel, short final band), the disarm composite lands correctly, and the latch is one-shot. Full host suite green.

**Expected on glass** (owner flash pending): celeste's frame ~42 → ~35ms (cmp 7ms deleted; CHROMEBRK \`cmp\`→~0.3ms), ~24 → ~28-29fps. Proof surfaces: the PUMP diag line grew \`fold=N\` (climbing during play = quiet frames folding; frozen = something disarms every frame), and PERF/CHROMEBRK carry the before/after.

Not attempted (recorded): folding CHROME frames (the desktop draws the root directly — no single source surface to synthesize from), and the P4 (no bounce to fold into; its composite already rides the PPA async).

## Comments (4)

### nikola-j — 2026-08-11

Night build complete — two T-Deck images are staged for the morning A/B (session scratchpad, `dist/current` holds A):

- **A `tdeck-A-fold.bin`** — the fold on committed sources (`1a5f113`). Expected: CHROMEBRK `cmp` 7→~0.3ms, PUMP `fold=N` climbing during celeste, ~24→~28-29fps.
- **B `tdeck-B-fold-o3vm.bin`** — A + the vendored Lua VM's 32 in-source pragmas flipped O2→O3 (build-time experiment only; sources reverted after, nothing committed). Isolates the S3's `-O3` VM question the #66 corrected lever list ranks first — the P4's 2-5% regression verdict doesn't transfer, and the S3 is the board where `-O3` bought moy_gfx +40%. Expected effect lands in DRAWBRK `render` / DRAW3 `resid` and `logic`.

Measurement per image: celeste, PERF DIAG on, no frameskip, ~1min of gameplay — PERF fps + DRAWBRK + DRAW3 resid + PUMP fold= + LUADRAW. P4 regression already on glass: 62/62fps unchanged, fold correctly inert (no bounce flush to fold into there).

### nikola-j — 2026-08-11

**Both morning flashes measured (owner-driven, T-Deck on glass, 2026-08-11).**

**A — the fold (`1a5f113` + the SHOW FPS toggle):** working exactly as designed. `fold=N` climbs every play frame (~26/s — overlays disarm, nothing misfires visually), CHROMEBRK `cmp` **7.2 → ~1.8ms** (the remainder is the scratch snapshot + fence), workstation frame **38–41 → ~32.5ms**, celeste **23–25 → 25–31fps**, SPI `idle≈0`. The fold ships as committed. Follow-up worth a note: pump CPU rose ~0.15→~0.6ms/band (the band fill+scale double-writes the game area where the memcpy wrote once) — a bezels-only fill per band would claw some back, low priority.

**B — A + the vendored Lua VM at `-O3` (build-only experiment):** **null.** fps 24–29, DRAW3 resid 14.2–15.6ms vs A's 13.5–16 — inside session noise. Same verdict as the P4's earlier 2–5% regression measurement, minus the regression: the S3's interpreter residual is not compiler-flag-bound either. The O2 pragma stands; nothing to commit, and the lever is now closed with data on BOTH boards.

Where that leaves celeste/S3: ~25–31fps with ~14–16ms of pure Lua interpretation as the floor. The remaining levers are the strategic tier — moycore (C play-path, deletes the MP engine slice + GC collects) with present-on-core-1 as the compatible tactical option. Both cheap levers are burned and recorded.

### nikola-j — 2026-08-11

Shipped, on-glass verified (fold verdict + the O3-VM null A/B in the thread). The bezels-only band-fill micro-follow-up stays noted here; nothing else pending. Closing.

### nikola-j — 2026-09-02

## 2026-09-02 — the fold is back, and it is one shared body on both S3 boards

The decline recorded in `tdeck_panel.py` ("needs moy_gfx kernels writing into the bounce slots") was wrong about the shape: the synthesis runs on the FEEDER and no slot crosses into Python. `native/moy_flush/moy_fold.c` (`cffc674`) carries the latch, the fence, the geometry check, the deferred composite the disarm performs, and both band gathers (straight-through for the T-Deck, rotated for the Guition), at any integer scale ≥ 1. On glass: CHROMEBRK `cmp` 5.1 → 1.5 ms on the T-Deck (a 128x128 cart at 1x, and the same at 2x with the zoom hint), 11.5 → 1.5 ms on the Guition (whose C fold had been scale-1 only, so every 128x128 cart composited on the CPU); PUMP `fold=N` climbs every play frame; the root is neither written nor read on a folded frame. petal quest went 34 → 62 fps on the Guition on this alone. Harness: tests/moy_flush_harness compiles the shipped file under -Werror and reassembles every band byte-for-byte against the disarm's composite; tests/test_flush_fold.py owns the routing pins.
