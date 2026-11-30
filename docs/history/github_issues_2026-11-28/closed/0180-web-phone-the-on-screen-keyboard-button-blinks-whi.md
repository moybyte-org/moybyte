# #180 — Web (phone): the on-screen keyboard button blinks while a cart plays — stale /assets payload

- **State:** CLOSED
- **Labels:** maturity:host, area:input, area:webview
- **Author:** nikola-j
- **Created:** 2026-07-31
- **Updated:** 2026-08-01
- **Closed:** 2026-08-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/180

## Description

**Owner report (2026-07-31), phone:** *"while on a phone in play mode playing battle city the keyboard button will appear and disappear around every 2 sec."*

## Cause

`web_boot.assets_json()` memoises the serialised payload and ships images **incrementally** (json.dumps over ~644KB of images was measured at 360–560ms in the worker, so this path matters). It also short-circuited the case "no new images to ship" straight to the *previous* payload:

```python
if not ship:
    _ASSETS[0] = key
    return _ASSETS[1]      # <- the old payload, whole
```

That conflates **"no new images"** with **"nothing changed"**. It is only reached on a memo MISS, i.e. something in the key *did* move — the cart title, the palette, the sheet/tilemap, or the **input hint** — and the stale payload carried all of those.

The blink follows directly:

1. The page re-fetches `/assets` whenever a draw references an image it lacks (the `imgWant` latch), throttled to ~1/s.
2. While a cart plays it gets back the **launcher's** payload, whose `input` is `null`.
3. `null` means "undeclared → show every control" (`applyInputHint`: `kbWanted = !INPUT || ...`), so the ⌨ button appears.
4. The next *frame* carries the cart's real hint (`["buttons"]` for Brick Siege) and hides it again.

A phone is where this is visible at all: the ⌨ summon only exists on the small tiers.

## Fix

Drop the early return. When the key changed but no images need shipping, rebuild the payload with **zero images** — the images *are* the bytes this incremental path exists to avoid; everything else is a few KB.

## Tests

`tests/test_web_worker_protocol.py::test_assets_payload_is_never_stale` → `firmware/web_runner/assets_hint_test.mjs`: the launcher offers every control (hint null); a running buttons-only cart's frames carry `["buttons"]`; **an asset re-fetch agrees**; the payload's cart title follows the running cart; and five repeated re-fetches never flip the hint (that steady state is exactly what the blinking violated).

## Method note

Found by measuring rather than reading: the hint rides every frame, so a flip is observable. It was **stable in node** across 600 frames of play, and stable under emulated-phone Chrome — which is what pointed at the *other* producer of the hint (the assets payload) rather than the frame path. Tooling: `pageshot.mjs` / `browsershot.mjs` (the latter grew phone/tablet emulation for this: `"device": {"width":390,"height":844,"dpr":3,"mobile":true}`).

Related: #179 (the other web bug found the same session).
