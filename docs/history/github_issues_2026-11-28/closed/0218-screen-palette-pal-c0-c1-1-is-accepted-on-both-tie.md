# #218 — Screen palette (pal(c0, c1, 1)) is accepted on both tiers and applied on neither

- **State:** CLOSED
- **Labels:** area:perf, area:carts, maturity:device, build:device
- **Author:** nikola-j
- **Created:** 2026-09-03
- **Updated:** 2026-09-03
- **Closed:** 2026-09-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/218

## Description

## What

`pal(c0, c1, 1)` — SPEC.md §6 / §12.1's **screen palette**, a display-time remap that
moves pixels already on the canvas — is accepted on both tiers and applied on neither.

- **Lua tier:** libmoy's `l_pal` routes a third argument of `1` to `moy_pal_screen`,
  which sets `canvas->spal`. `moy_present` is the verb that applies it, and moybyte
  calls it **nowhere** — grep the tree.
- **Python tier:** `DeviceCanvas.pal(c0, c1, 1)` and `DeviceCanvas.present(out)` landed
  with the rest of core 0.3's verbs, and `tests/test_spec_conformance.py` draws the
  `screen_pal` scene through `present` and matches the spec golden byte for byte. But
  nothing between the cart's `_draw` and the flush calls it either.

So a cart that sets a screen palette gets a silent no-op on every tier. That is the
failure shape `.claude/rules/shell.md` warns about — a mechanism promoted into one body
with no executable guard — except here the mechanism was never wired at all.

## Where it has to go, and why it is not a one-liner

The palette belongs to the **game** canvas, so the frame must be presented before the
console's own chrome is composited around it. Two shapes, and the tiers split on them:

1. **`sc is not gc`** (P4, Guition, the windowed WM): `FullscreenStackWM.composite_game`
   already reads every game pixel and writes it scaled into the system canvas. Present
   into a scratch and composite from that. Costs a source-buffer argument through
   `wm.composite_game`, `wm_windowed._blit_game`, `DeviceCanvas.blit_game` and the P4's
   PPA override.
2. **`sc is gc`** (T-Deck at 320×240): `composite_game` returns early — the game canvas
   *is* the panel buffer, so there is no copy to ride. The compositor ping-pongs two
   framebuffers, so present `_fbs[back]` into the other, `kick` that one and skip the
   swap; the canvas keeps its drawn pixels, which SPEC.md §12.1 requires for a cart that
   draws incrementally. Interacts with `RETAINED_FRAMES = 2` and the #113 scroll ring.

Presenting the SYSTEM buffer instead would be the one-liner and is wrong: on the scaled
tiers it would remap the letterbox bezel and the bar along with the cart's frame.

## What it costs — MEASURED on glass, 2026-09-03

**The per-pixel present pass is not viable, on any board.** Boards reflashed
with `mg_present` in the image, `diag 0`, min of 5, one 320x240 frame:

| | present, live palette | present, identity | frame budget (#66) | fps if wired this way |
|---|---|---|---|---|
| P4 | **8268-8426 us** | 14 us | ~16 ms @ 62fps | 62 -> ~31 |
| T-Deck | **10702-10851 us** | 16 us | ~18 ms @ 55fps | 55 -> ~26 |
| Guition | **10765-10911 us** | 18 us | ~24 ms @ 42fps | 42 -> ~22 |

It roughly HALVES the frame rate of any cart holding a screen palette. The
first estimate on this issue was 1.8-5.9 ms, bounded from `membench`'s memcpy
and per-pixel-loop rows; the real figure is ~2x the top of that bound, so the
bound was the wrong model and these numbers replace it.

**Locality is not the variable.** Three frame shapes were measured -- flat fill,
512-pixel colour runs, and a colour change every pixel -- and they land within
1.5% of each other (P4: 8268 / 8426 / 8397). So this is not a cache artifact of
a synthetic frame; it is what the pass costs.

**Nor is the hash.** `moy_wire_hash` over the 64 MOY64 wire words gives 62
distinct slots, mean probe length 1.03, worst 2. There is nothing to tune.

**What it actually is:** `resolve` (a plain 64-entry LUT pass over the same
frame) measures 1946 us on the P4 and 2507 on the Guition, so present is ~4.3x a
plain LUT pass on BOTH architectures. The reverse direction reads 2x the input
bytes (16-bit source, not 8-bit) and does three dependent loads into 2 KB of
scattered stack tables (`used`/`key`/`val`, 512 slots each) where the forward
direction does one load into 128 bytes. That ratio is the whole cost.

`membench`'s `resolve` row now runs at all: it sourced from a 76,800-byte
INTERNAL SRAM buffer that will not allocate on a live console, so the one number
this decision needed was `n/a` on every board. It sources from PSRAM now, which
is also the more faithful model -- a resolve riding the flush reads the canvas,
and an 8-bit canvas does not fit internal SRAM on an S3.

**The identity case is 14-18 us** -- one test, nothing written. So carrying the
verb costs nothing on the frames nobody uses it, and the cheap path below is
what makes the verb affordable rather than the presence of the state.

## Landed and published (2026-09-03)

- **moy-spec `main` @ `47fe434`** -- the composed screen palette (`3432616`) and the
  table-form `pal()` keying fix (`47fe434`); `libmoy` CI green on main, Pages
  deployed. SPEC.md 6 / 11 / 12.1 define the composition; `moy_present` is gone.
- **moybyte `dev` @ `6c88c7e`** -- Python tier folds via a private wire table;
  `present()`/`mg_present` removed; vendored clean at `47fe434` (libmoy, the p8
  importer, the conformance suite with `screen_pal`'s new golden).
- **On glass:** the P4, reflashed at this state, ran the full suite over serial --
  **15/15 pixel-identical**, `screen_pal` included. That earns `hashes.json`'s
  "confirmed by an ESP32-P4" line for the changed scene.

**The bug the fold exposed, fixed in the same push:** both p8 lanes shifted a
plain-array `pal({...}, p)` down by one (entry i onto colour i-1). PICO-8 keys by
colour, masked to 0-15. dungeons & diagrams keys its floor's 12 onto 1 (navy on the
BBS; a bright 12 under the shift) and pico off road leaves 7 on 7 (white; orange
under the shift). Invisible until the screen palette reached the canvas.

**What this deliberately does not do:** move a pixel already on the canvas. A
fade over a frame that is not redrawn, and a remap issued after drawing within a
frame, behave as the draw palette would. `pget` returns the index a pixel landed
as. Documented in SPEC.md 12.1, PICO8.md and `docs/moy_cart_api.md`.

**Left:** the T-Deck and Guition still carry this morning's pre-fold image (present-
era libmoy, shifted table keying) -- a rebuild + reflash brings them level; the
browser console on the dev server is already at this state.

## Comments (1)

### nikola-j — 2026-09-03

Closing. Every line of the "done when" list is met on hardware:

- **`pal(c0, c1, 1)` before `cls` recolours the frame on all three boards and the host.** All three boards reflashed from `dev @ 6fefe73`; the `screen_pal` conformance scene is pixel-identical to its golden (`ed2dd255…`) on the **T-Deck** and the **Guition** (frame pulled over serial and reduced on the host; the Guition also through the repaired harness itself), and the **P4** ran the full suite over serial: **15/15**. Host: the suite plus both DeviceCanvas lanes.
- **Bezel and OS bar not remapped on the scaled tiers.** The fold lives on the game canvas's own wire table; the system canvas resolves through its own. Visible in the 1024×600 pageshot of Dungeons & Diagrams: desk chrome unchanged around a recoloured window.
- **`screen_pal` passes on the reference console** — host, and on glass as above.
- **No measurable fps change with a palette held.** Dungeons & Diagrams (16 screen-palette entries restored every frame) on the P4: fps p50 **63**, at the cap with the rest of the roster.

Two things found on the way and fixed in `6fefe73`, both pre-existing: Lua carts on the Guition died at start because the p8 machine's 64 KB could not be allocated from that heap (now a truthful degrade to no-machine), and `tools/p4_conformance.py` could not run on an S3 at all (a whole-frame on-board grab, and the P4's port line state). The suite is now runnable on every board from the repo.

Published: moy-spec `main @ 47fe434` (spec, libmoy, the p8 keying fix), moybyte `dev @ 6fefe73`.
