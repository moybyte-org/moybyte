# #100 — [tracker] Web view — stream the console to a browser

- **State:** CLOSED
- **Labels:** tracker, maturity:device, area:webview
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-08-17
- **Closed:** 2026-08-17
- **URL:** https://github.com/moybyte-org/moybyte/issues/100

## Description

**Living tracker** — serving the running console to a browser over the draw-command protocol (host + device), via a persistent WebSocket.

**Maturity:** ⑤ device — host works; the device WS transport is now **confirmed on T-Deck glass** (#182, 2026-08-01: the page loads, the WebSocket comes up, the console streams). Slow but working — the ~72KB/s ceiling and the #76 perf gaps are what remain, not liveness.

**Known gaps / wishlist** (add freely):
- [ ] Device web-view perf: multi-second gaps, sub-10fps chrome, bandwidth pinned at the WiFi ceiling — #76
- [ ] Wire the device transport to per-WM-surface render (standing gate; flag off on device)
- [x] Verify WiFi↔LCD-DMA RAM coexistence on hardware (#38/#40 risk) — **held on the T-Deck** (#182, 2026-08-01), and independently again during the OTA download the same week (#101). One data point each rather than none; the risk is no longer theoretical-untested
- [ ] Device `feed_input` drops multi-char key batches (`last_key = _key_queue[-1]` wipes the queue) — pop ONE per frame like the host fix (#42 soft-keyboard swipe-typing lands whole words in one WS batch)
- [ ] P4 web-view wiring (under #58 / #84)

**Member issues:** #76 (nested below).

## Comments (3)

### nikola-j — 2026-07-17

Bug found by owner testing (Hop Quest showed no background in the browser) — **fixed in `6fadd7a`**: `RecordingLayer` deliberately left `map()` unrecorded ('no shipped cart draws a tilemap into a layer'), an assumption stale since Hop Quest's #66 layer diet paints its terrain via `lay.map()` in `_build_layer` — the browser received a cls-only deflayer (flat sky, no ground) while panel/host rastered correctly. Fix: map-into-a-layer now mirrors `Canvas.map`'s cell walk through the layer's bound recording `spr`, so the shipped stream carries every cell — ship-once economics intact (~29KB deflayer on frame 0, then reference-only blits, 0 bytes/frame). Regression test drives the real cart over the served stream and pins pixel-identity. `web_view.py` is staged to both boards, so the device web view picks this up on the next firmware build.

### nikola-j — 2026-07-23

Web view fixes shipped in df0a81a:

- **Black-screen-until-tap (both tiers, structurally):** the first-frame guarantee is now the shared `web_view.WsClientState` — per-connection SurfaceDelta + a keyframe latch the serve loop re-arms every push tick until THAT connection has been served one full frame. The one-shot kicks all had reload holes: the host's `/assets` dirty-arm could be consumed by the still-live old socket, and the device's recording-wanted edge never fires on a latest-wins replacement. Both `tools/web_console.py` and `moy_webserver.py` consume the same object now (`provider.mark_dirty` is the device hook); unit tests pin the arm/latch cadence on the device shape and the consumed-kick race on the host, plus an end-to-end cold-socket check (first message = full 483-op keyframe).
- **iOS tiny-canvas after soft-keyboard + PLAY:** `fit()` sizes off `visualViewport` (permanent resize listener + delayed re-fits after blur — iOS often fires no `window.resize` when the keyboard closes).
- **`alloc()` no longer blanks the retained buffer on same-size `/assets` refetches** (see #86 — the per-thumbnail black flash).

Device side (`moy_webserver.py` / `device_webview.py` / `web_view_page.py`) carries all of this at the **next firmware build** — needs the usual on-glass pass.

### nikola-j — 2026-08-17

Closing the tracker: its subject was sunset. The draw-command streaming stack — device frame push, `device_webview`, the recording canvas, stream mode, the Settings row, the host `web_console.py` — was deleted whole on the owner's 2026-08 decision (`docs/moycore_plan_2026-08.md` §3.2; `tests/test_streaming_sunset.py` pins the absences). Mirror-of-glass is the recorded accepted loss; a screenshot verb on the sync RPC is the open question, carried by the moycore plan's §3.4 track.

What this area verified on glass stays banked: the device WS transport held on T-Deck glass (#182), and WiFi↔LCD-DMA coexistence was confirmed twice (#182 + the OTA download). What survived the sunset — `moy_webserver`'s transport core, `web_view_ws`, `runtime/web_input.py` — exists for the §3.4 sync RPC. The browser today is the wasm head riding both board images (`moy_webhost`, 2026-08-15); its open work is tracked per feature (#192-era moycore plan, #193/#194/#195/#197), not by this tracker.

The gap list, dispositioned: #76 → closed with the sunset; per-surface device wiring → deleted with the stream; feed_input multi-char batches → moot (the deleted consumer); P4 wiring → closed via #84.
