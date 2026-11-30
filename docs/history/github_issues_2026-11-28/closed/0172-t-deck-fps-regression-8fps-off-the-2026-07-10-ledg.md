# #172 — T-Deck fps regression: ~8fps off the 2026-07-10 ledger, and it is in chrome (not the cart draw)

- **State:** CLOSED
- **Labels:** area:perf, maturity:prototype, area:tdeck
- **Author:** nikola-j
- **Created:** 2026-07-29
- **Updated:** 2026-08-03
- **Closed:** 2026-08-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/172

## Description

## Symptom

Owner-measured on glass 2026-07-29: **Brick Siege 45-47fps, Sky Run 50-51fps**. The ledger's last full-roster T-Deck session (#66, 2026-07-10, master + `-O3` + frameskip) has **Brick Siege 50-61** and **Sky Run 58-59**. Both carts are down ~8-9fps; **Sakura Lua is unaffected at 52-54**.

That last measurement is 19 days old and everything since (#155 covers, #163 `fill_spans`, #167 3D verbs, the #107 Lua marshalling diet, #170 audio, the #113 kinetic-scroll work) was measured on the P4 or on a single cart, so there is no recent whole-roster T-Deck baseline. This issue is the hunt for the ~8fps.

## Eliminated, each by measurement

| suspect | verdict | evidence |
|---|---|---|
| PSRAM temperature retune (#169, new that day) | **not it** | A/B on identical trees: Brick Siege **45** with the retune OFF vs **46-47** ON. Same or slightly worse without it |
| `-O3` on `moy_gfx` (#77) stopped applying | **not it** | the LINKED object's `.text` is `0x2780`, byte-identical in size to a pragma-on reference compile driven by the build's own command line; pragma-off is `0xb52c` (the O0 blowup, since the linked object gets no `-O` flag) |
| input routing got heavier | **not it** | new LOOP split: `hi=0.5 hp=1.1` -- ~1.6ms for handle_input + handle_pointer |
| the carts' own drawing | **not it** | Brick Siege `render=6.08-6.51ms`, inside the ledger's post-`-O3` band (5.8-7.3) |
| the #170 audio mixer | **unlikely** | Sky Run barely plays sfx and mixes on core 1, yet is down as much as Brick Siege; `audio=0.33-0.47ms` steady |

## Where it actually is

**`chrome`** -- the DRAWBRK remainder, i.e. the per-frame shell work inside `Workstation.frame()` that is not the cart's update/draw/audio.

Brick Siege @ 44-47fps (PERF DIAG ON, retune off, `fast_notemp` build):
```
PERF     cart=Battle_City fps=46 flush=2 draw=14
DRAWBRK  logic=1.15 render=6.08 audio=0.33 chrome=6.71
DRAW2    layer=0.00ms batch=0.33ms map=2.00ms text=0.96ms fill=5.53ms
DRAW3    spr=0.00ms shape=0.00ms img=0.00ms nspr=0 nshape=0
CHROMEBRK bar=0.00 cmp=0.01 cur=0.06 other=10.17
LOOP     n=110 frame=26.8 kbd=0.5 inp=0.5 sb=0.1 ws=23.9 (hi=0.5 hp=1.1 frm=22.3) diag=0.6 sleep=0.0 other=1.1
```

Sky Run @ 46-51fps:
```
PERF     cart=Sky_Run fps=51 flush=2 draw=12
DRAWBRK  logic=0.43 render=8.97 audio=0.44 chrome=2.05
DRAW2    layer=4.89ms batch=0.00ms map=0.00ms text=0.35ms fill=0.09ms
LOOP     n=146 frame=20.5 ws=18.2 sleep=0.0 other=0.9
```

So:
- **chrome is 6.7-7.1ms/frame on Brick Siege** and CHROMEBRK attributes essentially none of it to the things it names (`bar=0.00 cmp=0.01 cur=0.06`) -- it is all unnamed "other".
- **Sky Run's chrome is only 2.0-2.2ms**, so this is not a flat shell tax. Something in the per-frame shell work costs Brick Siege ~5ms more than Sky Run, despite both being fullscreen games with the bar hidden.
- Nothing is hiding outside the frame: LOOP `other=1.1`, `sleep=0`, kbd/inp/sb all ~0.5ms.

`chrome` = `draw - upd - cart - audio` where `draw = total_frame - flush`, so "other" is the `frame()` remainder: the WM `draw_stack()` walk and each layer's `draw(dt)`, `_flush_batches`, the gate/pointer bookkeeping. Which is exactly the area the v0.5 layer-stack work and #113's dirty/re-arm machinery landed in, after the 2026-07-10 measurement.

## Next step

**Time each layer's `draw()` inside the stack walk, keyed by `layer.id`, and print the top contributors.** Chrome-other is a walk over a handful of named layers, so that names the culprit directly instead of narrowing again -- and if the cost turns out spread evenly across the walk, that itself says it is the stack machinery rather than one layer. One build + flash.

If that does not settle it, the fallback is a bisect: build the 2026-07-10 tree, confirm Sky Run returns to 58-59, binary-search the ~30 frame-path commits since. Five or six build/flash/play rounds.

## Instrumentation shipped with this hunt (3c80d20, 714d385)

- **DRAW3** -- the rest of the render slice (per-sprite `blit565`, circ/line, paint images) + call counts, so DRAW2's "Python dispatch" leftover is measured rather than assumed.
- **LOOP** -- the AVERAGE frame per diag window by loop stage, with `other` and `sleep` separated. HITCH only ever fired on spikes, so steady per-frame costs were invisible; this is what found the gap.
- `_t_ws` split into `hi` / `hp` / `frm`.

## Measurement notes

- `PERF fps` and `LOOP frame` disagree (46 vs 26.8ms ~ 37fps) because PERF's fps is an EMA over painted frames while LOOP averages every loop iteration. Use LOOP for "where did the milliseconds go", PERF for "what does it feel like".
- DRAW2/DRAW3 buckets are last-frame values while DRAWBRK is an EMA, so the DRAW3 residual is noisy frame to frame -- read the trend.
- The first frame after a cart starts is a bake frame (`map=365ms` on Brick Siege) -- discard it.

## Comments (1)

### nikola-j — 2026-08-03

**Resolved 2026-08-03 — and the premise is retracted.** The regression was real (fps p50 52 → 44) but "it is in chrome" was a diagnostic artifact stacked on a diagnostic artifact:

- The old build's DRAWBRK charged Brick Siege's own `background()` restore (~4.4ms) to **chrome** — the bucket read as shell overhead because the backdrop ran before the render bracket opened. Fixed (charged to render, with a `bg=` split).
- The rest of "chrome" was the measurement itself: `run_desktop` armed `perf_capture` unconditionally, and the deep meters added after the 2026-07-10 ledger (per-layer walk timing, per-op canvas timers, hp split, EMA tail) cost ~1-1.5ms of every frame — plus `_maybe_diag_slow_logic`'s ~150ms heap walks every 2s, in the ledger build too.
- The genuine regression remainder was RAM (live set 638k → 1427k doubling every GC pause — the shelf's cover caches, see #186) and the #170 audio mixer's soft-float bursts (the every-2-3s jitter; now float+IRAM).

After the 2026-08-03 fixes (`83ac63f`): kid-mode Brick Siege p50 ~55.5fps, Bench frame p90 19-20ms / p99 28ms — past the old-UI build on both the mean and the tail. Full accounting in #66's 2026-08-03 ledger entry. The bisect log's `5ad9a55` verdict is retracted (its `fill=` criterion measured meter coverage, not speed).

Closing: the ~8fps is found, explained, and reversed with margin.
