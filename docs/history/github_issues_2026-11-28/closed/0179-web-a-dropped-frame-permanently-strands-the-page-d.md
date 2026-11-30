# #179 — Web: a dropped frame permanently strands the page (delta assumes lossless delivery)

- **State:** CLOSED
- **Labels:** maturity:host, area:webview
- **Author:** nikola-j
- **Created:** 2026-07-31
- **Updated:** 2026-08-01
- **Closed:** 2026-08-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/179

## Description

**Owner report (2026-07-31), tablet only:** *"When I click play it seems like nothing has happened, then if I drag in the middle the play menu appears, but it doesn't have a black background, the desktop is still visible on its edges."* Never reproduced on the desktop.

## What was wrong

The #76 surface delta ships `{"same":1}` for a surface it believes the client already holds — i.e. **every delta-encoded frame is undroppable**. The web runner's page deliberately drops frames: `page_tail.js`'s rAF loop keeps only the newest frame so a slow main thread never queues up (correct, and it predates the delta). Those two facts are incompatible.

Lose the one frame that carried a surface **in full** and that surface is stranded *permanently*: every later frame says "same", so the page keeps replaying its stale cache. The console is in the Library; the page is still painting the desk.

That is precisely the report — the world-flip frame is the big one, so it is the likeliest to be dropped:
- **"nothing happened"** — the flip frame was discarded; later frames are all `same`.
- **"a drag brings it up, with the desktop still at the edges"** — the drag makes the *grid* stream change, so that one re-ships; the wallpaper/backdrop surface is still "same", so the desk shows around the panel.

**Why only the tablet** (the owner's own diagnosis, and it is right): on a desktop the mouse moves constantly, which dirties the console and re-ships surfaces, so a stranded surface is repaired by accident within a few frames. A touch device has no hover — nothing repaints until you touch, so the stale screen persists.

## The fix

The transport stays lossy — that part was a deliberate, still-correct choice. What changes is that a drop is no longer *silent*:

1. `page_tail.js` counts a drop (an unrendered `pendingFrame` being overwritten) and posts `{t:"resync"}` — once per burst, 250ms debounce.
2. `worker.js` routes it to the console.
3. `web_boot.request_keyframe()` re-seeds this client: `SurfaceDelta.reset()` (forget every cached stream) + `wm.arm_surface_keyframe()` (no skip-draw) + `mark_dirty()` (so the frame is actually produced).

Recovery is exactly one full frame; delta encoding resumes immediately after, so #76's bandwidth win is intact.

## Evidence

Deterministic A/B through `pageshot.mjs`'s new `{"drop":N}` step (step the console, never replay the payload — exactly what the rAF loop does), comparing the page's retained index buffer against a clean run of the same navigation:

| run | result |
|---|---|
| reference (no drop) | — |
| **drop, no resync** | **57.5% of pixels differ** — the page is still showing the desk |
| drop + resync | 0.3% differ (clock/animation only) |

## Tests

- `tests/test_web_worker_protocol.py::test_dropped_frame_resync` → `firmware/web_runner/resync_test.mjs`: a world flip ships full streams; dropping it strands the page (nothing re-ships on its own); `request_keyframe` re-ships every surface in full; delta encoding resumes right after.
- `::test_page_reports_dropped_frames_to_the_console` — static wiring check across the three languages (page JS → worker JS → Python) that only ever meet in a browser.

## Spec

`docs/surface_model_v1.md` §6 gained a normative clause. The old text scoped drop-handling to `scr` under Phase D; that was too narrow — **any** invariant that depends on the client's cache matching the server's belief needs a repair path, not just a correct steady state.

## Still to verify

On the owner's actual tablet — that is the only device that reproduced it. The mechanism is pinned deterministically in the harness, but the tablet is the acceptance test.

## Tooling this produced

Both are in `firmware/web_runner/` and documented in CLAUDE.md:

- **`pageshot.mjs`** — headless screenshots: the real wasm console from `dist/` + the **real page replayer** (sliced from `runtime/web_view_page.py`, not a reimplementation) → PNG. Scenario steps `frames`/`shot`/`tap`/`hover`/`drag`/`key`/`py`/`note`, plus `drop` (lossy transport), `stain`/`unpainted` (sentinel: prove what a frame actually painted vs what is retained show-through) and `MOY_ASSET_DELAY` (async `getA()`).
- **`browsershot.mjs`** — the shipped page in real headless Chrome over CDP, no puppeteer; serves `dist/` itself, screenshots the canvas, and its `js` step evaluates in the page (hooking `df()` is how this bug was caught).

The protocol probes that preceded these showed bytes and surface ids — exactly the wrong evidence for a retention bug. Reach for a screenshot first.

## Comments (1)

### nikola-j — 2026-08-01

## Fixed and owner-confirmed — closing

The three-part fix in the body shipped: `page_tail.js` counts an unrendered `pendingFrame` being overwritten and posts `{t:"resync"}` (once per burst, 250 ms debounce), `worker.js` routes it, and `web_boot.request_keyframe()` re-seeds that client — `SurfaceDelta.reset()` + `arm_surface_keyframe()` + `mark_dirty()`.

**Reproduced deterministically before fixing it**, which is the part worth recording. This was a tablet-only report and the desktop hid it (a moving mouse repairs a stranded surface by accident) — so guessing from a protocol dump was never going to work. `pageshot.mjs` grew a `{"drop":N}` step that discards frames exactly the way the rAF loop does, which turned it into a number:

| | pixels wrong after a dropped world-flip |
|---|---|
| before | **57.5%** |
| after | **0.3%** |

Owner confirmed on the tablet afterwards (*"ok that is perfect"*).

Worth keeping in view for whoever meets the next one of these: the transport stays deliberately lossy, and that is still right. What changed is only that a drop is no longer *silent* — the page notices and asks for a keyframe. Any future delta-style optimisation has to preserve that property, because "undroppable frames over a lossy channel" is the actual bug class, not this one instance of it.
