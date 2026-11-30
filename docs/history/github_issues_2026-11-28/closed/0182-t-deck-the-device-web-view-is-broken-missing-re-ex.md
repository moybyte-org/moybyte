# #182 — T-Deck: the device web view is broken (missing re-export; the radio is fine)

- **State:** CLOSED
- **Labels:** maturity:prototype, area:webview, area:tdeck
- **Author:** nikola-j
- **Created:** 2026-07-31
- **Updated:** 2026-08-01
- **Closed:** 2026-08-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/182

## Description

**Owner report, 2026-07-31:** WiFi on the T-Deck seems broken. Filed with what is known so it stops being folklore — the symptom has not been characterised yet.

**Why it matters beyond WiFi itself.** Two shipped features ride it, and both are now unverifiable on that board:

- **OTA updates (#53)** — stable/beta channels, download to SD, install into the inactive slot, rollback. This was confirmed on hardware end to end when it shipped.
- **The device web view (#41/#22)** — serving the running console to a browser over a WebSocket as draw commands.

Neither has been exercised in a while, so it is unknown whether WiFi regressed or whether something in those paths did. The README now describes both as "worked when last tested" rather than as current capabilities, and points here.

**What is not known yet** (i.e. the first work):

- Does `WLAN.active(True)` / scan / connect fail, or does it associate and then fail to move traffic?
- Is it a regression from a firmware change, an OTA image, or the board/AP itself?
- Does the same build's WiFi work on the **P4** (WiFi there is the C6 over SDIO, an entirely different path — if the P4 is fine, that narrows it to the S3 build)?
- Is it related to the standing **#38/#40** risk — WLAN vs LCD-DMA RAM coexistence — which was always the open question on this board?

**How to look**, given the T-Deck's dead USB-CDC RX under the desktop (serial TX still streams, so print-based diagnosis works; there is no REPL to type into):

- `MOYBYTE_SKIP_VFS_BOOT=1` + a scratch `main.py` that only brings WiFi up and prints status, without the console running — separates "WiFi is broken" from "WiFi is broken *while the desktop runs*".
- If it associates but stalls, compare against the ~72KB/s ceiling the OTA download measured; a working-but-slow link looks like a hang.

## Comments (5)

### nikola-j — 2026-07-31

**Owner report, 2026-07-31 — first characterisation, and it narrows this a lot.** Pointing a browser at the device's web view gives:

- page shows: `Moybyte — device no assets (press \` for stats)`
- browser console: `GET http://192.168.1.155:8080/assets net::ERR_EMPTY_RESPONSE`

## What that rules out

**The page itself loaded.** `GET /` was served by the device, over TCP, from a DHCP address on the home LAN. So on this board, in this session: WiFi associates, gets an IP, the LWIP stack is up, the listening socket accepts, and the server moves real traffic (`PAGE_HTML` is not small). That answers the issue's first open question — this is not "`WLAN.active(True)` fails", and it is not a dead radio.

The failure is **`GET /assets` specifically**, and `ERR_EMPTY_RESPONSE` means the connection was accepted and then closed with **zero bytes** written — not a timeout, not a partial body.

## Why it's fatal rather than cosmetic

`getA()` gates everything: the page only opens the WebSocket live channel inside `getA().then(...)`. No `/assets` → no `/ws` → no frames, ever. So "the web view is broken" and "WiFi is broken" have looked identical from the outside, which is presumably part of how this became folklore.

## The one line of serial that decides it

`_accept_new` wraps `_dispatch` in `except Exception` and prints:

```
Moybyte web: request error: <exc>
```

…then closes the conn **without writing a response** — which is precisely an `ERR_EMPTY_RESPONSE` on the browser side. Serial **TX** works fine on this board (the 2026-07-10 verdict; only RX is dead), so **reproduce with a serial reader attached and read that line.** If it's there, this issue stops being about WiFi and becomes a handler bug; if it isn't, the conn is dying below the handler and it is a socket/stack question after all.

The prime suspect if that line does appear is memory: `/assets` is `json.dumps(provider.assets())` built as **one string in RAM** — palette + the full petme128 glyph table + the open cart's sheet + tilemap + every `images/*.moyimg` as base64 (#63 Fold 4). That payload has grown since the transport was last exercised, and the S3 is doing it with the console, LVGL and the WiFi stack already resident (the standing #38/#40 coexistence risk). A `MemoryError` there produces exactly this symptom.

## One caveat on this data point

The same session also hit a hard editor freeze on this board (#183 — device hung, no serial output). **If the board was already hung when the browser was pointed at it, this observation is a consequence of that, not an independent bug** — a hung loop never runs `poll()`, so nothing gets served. Worth confirming that the web view was fetched from a freshly-booted, responsive board before treating the `/assets` failure as its own defect. Either way the page load is evidence WiFi came up.

Given the above, this issue's title framing ("WiFi appears broken") probably wants narrowing once the serial line is read — the radio is not the thing that failed here.

### nikola-j — 2026-07-31

## Root-caused and fixed — and it was never WiFi

Owner confirms the board was **restarted** after the #183 freeze, so the web-view attempt was made against a healthy, booted device. That makes this an independent bug, and it reproduces off-device.

**`moy_webserver` never re-exported `effective_input_kinds`.**

`device_webview.WebView.assets()` reaches for it through the module handle:

```python
input_kinds = self._web.effective_input_kinds(ws)      # device_webview.py:462
```

`self._web` is `moy_webserver`, whose whole job is to re-export the shared `web_view` names. That one was missed when #42 Thread 3 added the function (`0bb5066`, 2026-07-21). Reproduced on CPython against the real device module:

```
>>> moy_webserver.effective_input_kinds
AttributeError: module 'moy_webserver' has no attribute 'effective_input_kinds'
```

The failure chain is exactly the reported symptom:

1. `GET /assets` → `_serve_http` → `provider.assets()` → **AttributeError**
2. `_accept_new` catches it ("a bad request must not crash the loop"), prints one serial line, and **closes the conn having written zero bytes**
3. browser: `net::ERR_EMPTY_RESPONSE`
4. the page's `getA().then(connect)` never resolves → **the WebSocket is never opened**, so the live channel is dead and the page shows "no assets"

So the device web view has been 100% broken since 2026-07-21, for a reason that has nothing to do with the radio — WiFi associated, got a DHCP lease and served the page all along. `GET /` worked in the same session because the page is a constant.

**Why it shipped green:** the only test covering this wiring (`test_input_hint.py`) *greps device_webview's source text* for the call. The call was correctly written; the thing it called did not exist. Nothing ever executed it.

### Fixed

- `moy_webserver`: re-export `effective_input_kinds`, with a comment on why a missing re-export here is invisible until a browser connects.
- `_serve_http`: build the `/assets` body **before** writing anything and answer a failure with a real **500 `assets error: <exc>`**. A zero-byte close is indistinguishable from a dead radio in a browser — which is precisely how this became "WiFi is broken" folklore on a board with no REPL to ask.

### Tests (they fail without the fix, verified by reverting)

- `test_every_name_device_webview_reaches_through_this_module_exists` — ASTs `device_webview.py` for every `self._web.X` / `moy_webserver.X` and asserts the module actually exports it. The existing re-export test is a **hand-maintained list**, which is what drifted; this one derives the requirement from the consumer, so the whole class of bug is netted, not just this instance.
- `test_device_assets_handler_returns_a_real_json_body` — drives `GET /assets` through the **real** `WebView.assets()` → `_WebProvider` → `_serve_http` (device_webview imports fine on CPython) and asserts a 200 with a parseable payload. No fake provider standing in for the thing under test.
- `test_device_assets_failure_answers_500_not_an_empty_close`, plus a no-WM case for the guarded hint lookup.

### Still open here

The radio itself is **unverified**, just no longer implicated by this report. What is now known: association, DHCP and HTTP serving all work. What is still untested on this board is **sustained** traffic — the WebSocket push loop and the OTA download — so this issue stays open for that, but the title's premise should probably narrow to the transport rather than WiFi.

Worth a re-test on glass after the next flash: the page should go straight to `live`.

### nikola-j — 2026-07-31

**Owner, 2026-08-01:** confirming the narrowing above — WiFi on the T-Deck works. The web view is the broken thing, and only it.

So the title's original premise is retired: this is a transport bug, not a radio one. Retitled to match. The README and the project site said "WiFi on the T-Deck is currently broken" on the strength of the old framing; both now say the web view is broken and that WiFi associates, takes a lease and serves the page.

Still open here, unchanged: the fix is unverified on glass, and **sustained** traffic (the WebSocket push loop, the OTA download) has not been exercised on this board in a while.

### nikola-j — 2026-08-01

Closing: root-caused, fixed, and **verified on glass** — owner brought the web view up on the T-Deck and the page went to `live`.

The bug was never the radio. `moy_webserver` failed to re-export `effective_input_kinds`, so `GET /assets` raised inside the handler, `_accept_new` swallowed it, and the connection closed having written zero bytes — `net::ERR_EMPTY_RESPONSE`, "no assets", and no WebSocket, because `getA()` gates `connect()`. WiFi had been associating, taking a DHCP lease and serving the page the whole time. Broken since `0bb5066` (2026-07-21).

Also hardened: `/assets` now builds its body before writing anything and answers a failure with a real **500 `assets error: <exc>`**, so the next handler bug shows up as a named error in the network tab instead of a silent empty close indistinguishable from a dead radio.

Tests: an AST-derived contract test (every `self._web.X` device_webview reaches for must exist on the module — the old re-export test was a hand-maintained list, which is exactly what drifted), plus the real handler driven end to end, plus the 500 path. All fail on the unfixed code.

**One leg of this issue's original scope stays unverified: OTA over WiFi on this board.** What is now proven is association, DHCP, HTTP serving and a sustained WebSocket push at 30–40fps — which is most of what OTA needs, and enough that "WiFi is broken" is no longer a live theory. If an OTA download does fail, it deserves a fresh report with its own evidence rather than reopening this one, since nothing here points at it any more.

Perf of the transport itself (owner: "will need to be optimized") is #76/#153, not this.

### nikola-j — 2026-08-01

## Verified on glass — closing

**Owner, 2026-08-01:** the web view works on the T-Deck. Slow, but it serves the page, brings the WebSocket up and streams the running console.

That closes both halves of this issue:

- the `/assets` defect is fixed and confirmed on hardware (`33c1a83`) — the missing `effective_input_kinds` re-export, dead from 2026-07-21 to today;
- **sustained** traffic, the part left open after the root-cause, is now exercised. The WebSocket push loop runs on real hardware, which also puts one on-glass data point under the standing #38/#40 WiFi↔LCD-DMA coexistence risk instead of none.

"Slow" is expected rather than a new defect: that board's WiFi moves ~72KB/s (the ceiling the OTA download measured independently), and the draw-command protocol exists precisely because raw framebuffers at 153KB/frame are hopeless against it. Light screens ~30-40fps, the heavy launcher ~18fps. If it wants improving, that is a transport/protocol issue, not this one.

Docs corrected to match, since the project site is public now and was carrying the old claim: README, the site's status chip (warn → ok) and CLAUDE.md all said "broken on the T-Deck right now" and now say it works and name the bandwidth ceiling as the limit.
