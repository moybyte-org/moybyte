# #86 — UI performance: launcher shelf drag repaint + cover pipeline

- **State:** CLOSED
- **Labels:** tracker, area:perf, maturity:device, area:launcher, build:device
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-07-27
- **Closed:** 2026-07-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/86

## Description

The shell/UI sibling of the cart-perf ledgers (#66 game loop, #77 native gap): the Library shelf's continuous left-right scrolling exposed the desktop repaint floor on both boards.

## Measured (2026-07-14, on glass)

- **T-Deck 320x240:** a full home repaint is ~120-160ms (HITCH `chrome=`), so a shelf drag ran ~7fps. First sweep across the shelf froze up to 1.9s per screenful: ONE 320x240 RLE cover decoded interpreted costs **0.5-1.7s** (Battle City's 15KB cover = 1.7s).
- **P4 1024x600 (windowed root):** full home repaint ~130-220ms; the new `home(...)` split names it: **wp=20 grid=95-140 bar=3**. Matches the pre-existing measurement in `wm_windowed.py` ("the original Library-backed root measured ~124ms/frame") — the shelf didn't create the floor, continuous scrolling just pays it on every drag sample where the old pager paid once per flip.
- Idle is genuinely free on both boards (redraw gate holds; no repaints for 30s+ stretches).

## Shipped (commit a53f473)

1. **Cover builds budgeted + time-sliced**: at most one `_CoverJob` advances ~8ms per frame (resumable RLE decode with C-level slice fills, ~10x the old inner loop; then an xmap crop, a row per clock check). No frozen frames; covers pop in over frames; pixel-identical to the one-shot decode (test-pinned).
2. **Drag-scroll partial repaint**: eligible mid-drag frames skip the wallpaper backdrop + panel chrome entirely and repaint only the inflated grid band + cards + scroll UI + bar strip. Gated on `RETAINED_FRAMES` (ping-pong stale-by-2), two prior full paints with unchanged statics, nothing animating, cursor inside the band; release resumes full paints. Byte-identical to a full repaint (test-pinned); 13/13 drag frames took the path in the host desktop sim.
3. **Instrumentation**: `home(wp= grid= bar=)` on the P4 PERF line + T-Deck HITCH, plus a periodic HOMEBRK line (DRAWBRK/CHROMEBRK are cart-gated and never fire on the home screen).

## Open

- [ ] **On-glass verify the partial path**: drag the shelf, read `home(wp=0 grid=X bar=Y)`. If `grid` drops to ~30-50ms → done for drags. If it stays ~100ms, the gap is likely **alloc-triggered GC landing inside the timed section** (P4 collects are 50-70ms) → next lever is an alloc diet / GC pacing for the shelf draw.
- [ ] **Precache the cover thumbnails**: stop decoding full 320x240 covers at scroll time at all — derive a small card-size thumbnail ahead of time (at seed/re-seed, cart save, or first sight: e.g. `images/thumb.moyimg` next to the cart or a derived cache dir keyed by cover mtime), and have the shelf load the thumb directly. Kills the pop-in window AND most of the `_CoverJob` device cost; the sliced builder stays as the fallback for carts without a thumb.
- [ ] **Regenerate the shipped covers**: `tools/gen_covers.py` captured the host mouse cursor into several covers (Hop Quest, Pixel Pet, Sky Run...) — cosmetic, visible on the shelf.
- [ ] **Extend the partial repaint to the picker** (same shelf over the dot-grid backdrop) and consider covering keyboard-nav scrolls (currently drags only).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_011VZ6gDYc9axTuzovJfc6Sv

## Comments (4)

### nikola-j — 2026-07-14

**Cover thumbnails: owner-verified on glass (2026-07-14, P4).** Finished cover crops now persist as validated sidecars (`<cart>/thumbs/<w>x<h>.mct`, stamped against the cover blob — an edit invalidates), so boots / re-scans / LRU refills read a few KB per card instead of re-running the 0.5–1.7s time-sliced decode. First boot after the flash decoded + wrote all 23; owner confirms covers work (subsequent boots fill the shelf from sidecars). Store fns `load_cover_thumb`/`save_cover_thumb` in moy_carts; wired in `console._cover_for`; 4 host tests.

### nikola-j — 2026-07-14

Persistent cover thumbnails landed on master as `4db0f9c` — sidecar format + invalidation recorded in CLAUDE.md and the #66/#86 comments.

### nikola-j — 2026-07-23

Two shelf-cover fixes shipped in df0a81a (host web console):

- **The black flash per built thumbnail is gone.** Every finished cover triggered the page's `imgWant` → `/assets` refetch (the designed self-healing loop), but the page's `alloc()` blanked the whole retained pixel buffer on every fetch — one visible black flash per cover. `alloc()` now reallocates only on a REAL canvas-size change (guard test pins the rule, including the `!idx` term that keeps the 320×240 tier's first paint alive).
- **The host now ships the whole shelf ONCE**: `/assets` calls `ws.prebuild_covers()` (new `Launcher.cover_specs()` mirrors the card-draw geometry; the build loop re-arms the 8ms slice budget to completion — one small sidecar read per cover after the first session), so the payload is complete and the per-cover refetch loop never runs. A selection move can still miss its shorter crop once (invisible, one refetch).
- **The device deliberately keeps the budgeted pop-in + self-healing refetch** (a first-boot prebuild without sidecars would stall the single-threaded loop for seconds per shelf); the alloc fix makes its refetches invisible too at the next firmware build.

### nikola-j — 2026-07-27

Closing — all four open boxes shipped and verified:

- **Partial repaint on-glass verified** and extended well past this issue's ask: the #113 scroll-as-blit path (shift + exposed-band repaint) runs on the live shelf and the picker (33/0 shift/band frames), and the desk/statics caches landed via #155.
- **Cover thumbnails precached**: `thumbs/<w>x<h>.mct` sidecars (`4db0f9c`), then the idle prefetch + image prebuild (`1928a3d`/`daa58ef`) — a desk/picker transition is one frame; per-size crop sidecars were later retired in favor of RAM run caches (#155's decode work made them net-negative).
- **Covers regenerated** without console overlays (`3ffa5cd`).
- **Picker extension**: done (same mechanism, #113/#155).

Living numbers are #58's ledger (post-L2 re-sweep 2026-07-27); the remaining shelf-family lever (dispatch, not covers) is #163.
