# #76 — Device webview is slow — multi-second gaps, sub-10fps chrome, bandwidth pinned at the WiFi ceiling

- **State:** CLOSED
- **Labels:** area:perf, maturity:device, area:webview, build:device
- **Author:** nikola-j
- **Created:** 2026-07-07
- **Updated:** 2026-08-17
- **Closed:** 2026-08-17
- **URL:** https://github.com/moybyte-org/moybyte/issues/76

## Description

On-device WEB VIEW streaming (device → browser) measured on the full `refactor/shell-ux` build. Playable-ish for light carts but slow and stuttery, especially on chrome/launcher screens.

## Observed (browser console `[moybyte]` telemetry)
- **Chrome / launcher screens:** dev **1–14 fps**, worst gap **700–3269 ms**, per-frame browser `draw` up to **~795 ms**; a `unknown` counter climbs to 200–400.
- **Running carts:** better when the cart is fast but with big stalls — Brick Siege dev **4.5–42.5 fps** (worst gap up to 1212 ms, `tx` up to **1142 ms**); Sky Run dev **9–48 fps**; Sakura dev **0.5–19 fps** (worst gap up to **3269 ms**, `draw` up to **1025 ms**).
- **Bandwidth** peaks **~60–76 KB/s** — pinned at the ~72 KB/s MicroPython-TCP/WiFi ceiling.
- **Heap** swings 2815–6417 KB (dips to ~2.8 MB — watch WiFi↔LCD-DMA RAM pressure, #38/#40).

## What's ALREADY optimized (so this is NOT the bottleneck)
The transport is the #41 design: a **persistent WebSocket** (no per-frame HTTP handshake), a **draw-command protocol** (records the cart's per-frame draw calls, **never the raw framebuffer**), with **ship-once cached sprites** (`defspr`/atlas, `gen` lock-step). So it is not re-sending pixels or re-defining sprites per frame.

## Remaining bottlenecks + the lever
- **Still bandwidth-bound at the ceiling.** The FULL per-frame draw-command list is re-recorded + re-sent every frame — **every surface, including the static top bar/chrome that didn't change**. On a busy cart (~120 `spr`-by-index + `map` + primitives) or the heavy launcher, that command stream alone hits ~72 KB/s → the multi-second `tx`/gap stalls.
- **Device-side servicing latency.** The single-threaded `run_desktop` loop services the WS BETWEEN frames, so a slow device frame (launcher ~18 fps) or a stalled send surfaces as the big worst-gaps.
- **Browser-side draw spikes** (~800–1000 ms) on heavy screens; investigate the `unknown 200–400` counter (dropped/unacked frames?).
- **The lever (Stage 9, already built host-side):** per-WM-surface streams + **delta** — only re-send a surface whose commands actually changed. The static bar/chrome stops re-transmitting each frame → less bandwidth, fewer stalls — an incremental win ON TOP of the existing WS + `defspr` stream. The device transport for this is currently unwired (`surfaces_on=False`); wiring + delta-ing it is the concrete next step.

Not a blocker (webview off by default; standing #38/#40 unverified area). Follow-up perf pass. Related: #41 (WS transport), #22 (web view), #66 (perf ledger), #75 (cart-side fps).

## Comments (4)

### nikola-j — 2026-07-07

## The lever is BUILT: device wiring + per-surface DELTA (branch `perf/frame-path-75-72`, commit 84be55b; host-verified, awaiting hardware)

What shipped (details in the commit message):
- **`web_view.SurfaceDelta`** (shared host/device): per-client change tracking over the Stage-9 surface streams — an unchanged surface goes down the wire as a ~30-byte `{"same":1}` stub the browser replays from a new page-side `SURF` cache. Cache-coherence is exact: the delta forgets on connection reset AND on an atlas-gen change, lock-step with the page wiping `SURF` alongside `ATL`/`LAY`.
- **Device wiring**: `surfaces_on` now follows the recording gate in `moy_webserver.begin_frame` (zero cost while no browser), and `_push_frame` serves + deltas the streams. Flat cmds are dropped in surfaces mode (double-shipping defeated the point); flat remains the no-surfaces fallback.
- **Launcher sub-surfaces**: the home draw marks wallpaper / grid / bar separately — previously they were ONE surface, so a live wallpaper re-shipped the whole home every frame. This is the piece that makes the delta bite on the worst screen the issue names.
- Host web console speaks the identical wire (one delta per WS connection).

**Measured** (host bench in device wire mode — atlas sprs, not the host's inline pixels):
| regime | old device wire | delta | |
|---|---|---|---|
| launcher + live wallpaper | 5.8KB/frame | **3.7KB/frame** | −36% |
| playing cart (Letter Blitz) | 2.7KB/frame | **1.9KB/frame** | −29% |

At the ~72KB/s WiFi ceiling that lifts the launcher stream ceiling from ~12 to ~19fps; the host page (which double-shipped flat + surfaces) drops to ~⅓ of its old wire outright. The remaining bytes are the surfaces that genuinely change (the wallpaper/cart), as expected — further wins are content-level (e.g. a still-wallpaper mode, see the #66 launcher profile).

**Verification:** 902 tests green — SurfaceDelta unit tests, a wire-level two-frame pixel-identity proof through the SURF-cache twin (`replay_delta_surfaces_to_canvas` + persistent atlas), updated page-source guards, and the real-localhost WS round-trip now asserting frame 1 ships full + frame 2 stubs unchanged surfaces.

**Still needs hardware:** the real-WiFi WS session (the standing #38/#40 coexistence caveat), browser-feel on the T-Deck, and fresh `[moybyte]` telemetry numbers to compare against this issue's baseline (dev fps / worst gap / KB/s).

### nikola-j — 2026-07-07

Status close-out for the 2026-07-08 branch merge: the transport work is **shipped host-verified** — per-WS-connection SurfaceDelta with gen-aware `{"same":1}` stubs cut the launcher's device-wire from 5.8 → 3.7KB/frame and the host page to ~⅓ of the old wire; page-side SURF cache wipes with ATL/LAY on gen change; pixel-identity tests cover the replay. **Still open on this issue:** on-hardware verification of the felt fps over real WiFi (the ~72KB/s TCP ceiling still bounds it) and the per-surface render gate on the device transport (`web_view.surfaces_on` stays off on device pending that wiring).

### nikola-j — 2026-07-08

**Host-side wire findings relevant here (2026-07-08, working tree):** three transport optimizations landed for the host web console, and two of them live in the SHARED emitters/page (`web_view.py` + `web_view_page.py`), so the device webview inherits them on the next build:

1. **b64 full-frame blits** — the game-viewport/wallpaper composites now ship as `["img", x, y, w, h, b64, scale]` (~1.4 B/px) instead of JSON int-list sprs (~3.3 B/px); the page + both replayers handle the scale field. Bonus: an UNCHANGED frame produces an identical b64 string, so the #76 per-surface delta stubs a static game entirely (measured: static playtest 253 KB/frame → 3.8 KB/frame).
2. **`print` carries its font scale** — big text costs characters on the wire, not per-glyph rects (typing frames 86 KB → 11 KB at 2×). Device fs is always 1, so its wire form is unchanged.
3. **Zero-idle-push streaming** (host `web_console.py` only so far) — step_frame stops forcing a redraw; a static screen pushes nothing (1 s keepalive), the keyframe rides the /assets fetch. Idle desktop ≈ 2 KB/s over a VPN. The device's `moy_webserver` loop still forces per-poll frames — porting the same idle gate + keyframe-on-assets there looks like the cheapest remaining lever alongside wiring the per-surface streams.

### nikola-j — 2026-08-17

Closing as obsolete: the thing this issue profiles no longer exists. The streaming web view — frame push, recorder, draw-command protocol, per-surface delta (the "Stage 9 lever" this issue named as the next step) — was deleted whole in the 2026-08 streaming sunset (`docs/moycore_plan_2026-08.md` §3.2, owner decision; `tests/test_streaming_sunset.py` pins the absences). The browser story is the wasm head (`firmware/web_runner`), which rasterizes locally and holds 60 fps in real headless Chrome — no per-frame WiFi traffic to optimize. What survives of the transport (`moy_webserver`'s socket/HTTP/WS core) waits for the §3.4 sync RPC, whose performance questions are its own, not this issue's.
