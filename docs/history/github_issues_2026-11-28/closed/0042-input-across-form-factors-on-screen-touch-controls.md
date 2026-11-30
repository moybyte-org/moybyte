# #42 — Input across form factors: on-screen touch controls + web/phone keyboard + unified input model

- **State:** CLOSED
- **Labels:** maturity:spec, area:input, build:host
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/42

## Description

## Input across form factors: on-screen touch controls + web/phone keyboard + a unified input model

The cart input model assumes **physical controls**: `btn`/`btnp` read a d-pad + A/B, fed on the T-Deck by the keyboard (WASD/Z/X) and trackball. That breaks the moment the display is **touch-only** — a phone in the web view (#22 / the displayless dongle #41) has no d-pad, no game buttons, and only a *soft* keyboard. So `btn()`-based games (most of them — Brick Siege, Hop Quest, …) are currently **unplayable on a phone**. This issue is the input story across all three surfaces: T-Deck hardware, desktop browser, phone touch.

### Thread 1 — On-screen touch controls (virtual gamepad)
An optional overlay that feeds `btn`/`btnp`, so any button-based cart becomes touch-playable **with zero cart changes**:
- A **virtual d-pad** (left/right/up/down) + **A/B** buttons, drawn with the indexed canvas (host == device) so it streams to the web view for free and also works on the T-Deck touchscreen.
- **Device-drawn into the frame** (preferred over a client-side overlay): the device composites the pad into the streamed frame, and touch coords map to button state — one implementation that works identically on the T-Deck touchscreen and every web client.
- **When to show:** always on a touch-only display (phone/web); a toggle on the T-Deck (it has real buttons). Possibly driven by what the cart uses (a cart that only reads `touch` shouldn't get a d-pad; one that reads `btn` should).
- Keep it out of the cart's 320×240 play area where possible (or a translucent overlay), and don't break carts that read raw `touch`.

### Thread 2 — Keyboard on the web view / phone
- Desktop browser → device keys already works in #22 v1 (keydown → `key`/`type_char`, WASD/arrows/Z/X/Enter/H → buttons). Make sure that stays solid and the symbol palette (`= [ ] { } < > %`) is reachable.
- **Phone soft keyboard:** a phone has no physical keyboard, so the code editor needs to **summon the on-screen keyboard** (focus a hidden input / a "type" affordance) and route its keys to the device `key`/`type_char`. Figure out the trigger (tap the editor → keyboard up) and teardown.
- Decide the mapping for keys a phone keyboard lacks vs the device's expectations.

### Thread 3 — Unified input model ("figure out input")
Define how the three sources feed the cart API so carts work everywhere unchanged:
- **Sources:** T-Deck (keyboard + trackball + GT911 touch), desktop browser (mouse + hardware keyboard), phone (touch + soft keyboard + the virtual gamepad).
- **Cart API stays:** `btn`/`btnp` (buttons), `touch` (x/y/tap), `key`/`keyp` (#11). Every source maps onto these.
- A cart could **declare what it uses** (buttons / touch / keyboard — e.g., a manifest hint) so the runtime shows the right controls (virtual pad only when `btn` is used; soft keyboard only when typing).
- The web/forwarding path (#22 `ConsoleDriver`) and the device path should share one mapping definition so behavior is identical.

### Design leanings / open questions
- Virtual gamepad: **device-drawn into the frame** (one impl, streams for free) — confirm vs a client-side HTML overlay (crisper, but two implementations + only the web view).
- Standard layout (d-pad left, A/B right) vs per-cart custom.
- Auto-show heuristic (cart-declared needs) vs a manual toggle.
- Soft-keyboard summon UX on a phone.

### Why now-ish
This is the **gating input work for the phone-as-screen vision** (#41): without touch controls, the displayless dongle can only run `touch`-native carts. It also improves the T-Deck (tap-to-play) and the desktop web console.

Related: #22 (web console input forwarding), #41 (displayless dongle — touch-only), #11 (`key`/`keyp`), #30 (touch-drag already added to the sprite editor), #35 (Brick Siege — `btn`-based, would become touch-playable). No build now (perf-freeze) — design + scoping.

## Comments (6)

### nikola-j — 2026-06-29

**Thread 1 (on-screen virtual gamepad) implemented + on master** (`29d255c`).

- d-pad (bottom-left) + A/B (bottom-right) overlay drawn over a running cart with existing canvas verbs; feeds the existing `btn()`/`btnp()` so button-carts are touch-playable with **zero cart changes**.
- New `input.inject_button` seam mirrored **host + device**; the pad computes its own press/release edges and forces membership in the *same* `_pressed`/`_released` sets the keyboard feeds (no parallel mechanism). `btnp` fires once per press; release once.
- Pad-zone touches are consumed (don't leak to `touch()`); touches outside pass through. gamepad-B is injected after the in-cart bar reads its B edge, so it reaches the cart.
- **Settings → GAMEPAD** toggle persisted in `system.json`; default ON for touch-only/web, OFF on the T-Deck.
- 620 host tests pass (+15 gamepad), incl. dual-backend `inject_button` parity.

**Threads 2 (phone soft-keyboard) + 3 (unified input model) remain open** on this issue.

**Device smoke-test:** Settings → GAMEPAD → ON, open a `btn`-based cart (Battle City / Hop) and confirm the on-screen d-pad/A-B move + act; confirm a `touch()`-cart still gets taps outside the pad zones. Left open for the device pass + Threads 2/3.

### nikola-j — 2026-07-16

**Thread 2 (phone soft keyboard) shipped (2026-07-16, on master), host-verified over the web console:** a ⌨ toggle pinned to the canvas corner (touch-only via the same hover/pointer media query that gates the virtual gamepad) focuses a hidden input so the OS keyboard opens; typed characters are read by diffing the input's value against a single-space sentinel (soft keyboards report keyCode 229/'Unidentified', so the value delta is the only reliable signal) and routed through the existing {type:'key'} wire — zero protocol/server changes, = [ ] { } < > % all pass. Backspace and Enter handled; autocapitalize/autocorrect off.

Owner-tested on-phone and fixed in the same pass: multi-char input events (swipe-typing/autocorrect words) no longer collapse to the last letter — ConsoleDriver.type_char became a queue feeding one char per frame; the keyboard no longer shrinks the canvas to a stamp (fit() sizes by width while the input is focused); the virtual gamepad hides while typing and returns on close.

**Device follow-up:** the T-Deck's device_webview.feed_input has the identical last-wins collapse (last_key = _key_queue[-1] then wipes the queue) — it should pop one per frame like the host fix; needs an on-glass pass. **Thread 3 (unified input model) remains open.**

### nikola-j — 2026-07-20

Thread 3 implemented (local master, not yet pushed): optional manifest "input" hint ([buttons/touch/keyboard], absent → show everything) threaded moy_carts→gen_device_carts→/assets→page JS gating the virtual gamepad + soft-keyboard summon; modeled on tap_red v5 (touch), battle_city v7 (buttons), letter_blitz v13 (keyboard+touch). Deduped the host web console's hand-rolled button table onto the shared web_view.apply_events (fixes a real drift: Backspace→HOME outside text mode now matches the device). Also mirrored the feed_input one-key-per-frame fix into device_webview — NEEDS ON-GLASS VERIFY. 15 new tests.

### nikola-j — 2026-07-21

## Phone touch-layout rework shipped — `6c52f1d` (2026-07-21, owner-verified on an iPhone 13 mini)

The floating ⌨ toggle is gone from the canvas. It was pinned over the top-right corner — exactly the console's OS status zone / context-X — so on a phone it ate the exit button's taps. The page's touch layout is now:

- **One bottom control bar, three groups:** joystick left, a small always-present middle cluster (⌨ + ☰) center, B/A right. Nothing floats over the canvas.
- **The input hint now gates only the game controls** (joystick + A/B on `"buttons"`, ⌨ on `"keyboard"`); the ☰ HOME/exit button never hides — previously a `["touch"]`-hinted cart hid the whole bar and lost its exit affordance.
- **Typing keeps the middle cluster** (dismiss + exit stay reachable); only joystick/A-B hide to give the canvas room.
- **Long-press guard** (touch-scoped): `-webkit-user-select:none` + `-webkit-touch-callout:none` page-wide (iOS ignores plain `user-select` — holding hold-to-exit/a direction started the selection magnifier) and `contextmenu` swallowed on the canvas/bar only (Android). Desktop selection/right-click untouched; `#kbin` stays selectable.
- **Viewport-scaled controls** (`min(px, vw)` + `flex-shrink:0`): the added ⌨ overflowed a 375px screen and flex squashed the joystick half off-screen/overlapping. The row now fits down to ~340px, full size on wide screens; ⌨/☰ deliberately small (40px cap) per owner feedback.
- **Single-row header on phones:** drops the "— device" suffix + the backtick stats hint (it wrapped to two rows on the 13 mini).

Tests: the page suites now pin the in-bar placement, the touch-scoped selection guard, and the desktop media-query hide (131 passing). `docs/moy_cart_api.md` notes the always-visible HOME button.

**Still open here:** Thread 3's remaining design (cart-declared needs vs manual toggle is settled by the manifest hint; the shared source↔API mapping question stands), and a discoverability nit for later: nothing hints that HOLDING ☰ exits a game — a fill-progress ring on the button while held would mirror the on-device toast.

### nikola-j — 2026-07-21

**Owner decision (2026-07-21): Thread 3's remaining design item folds into #65.** The shared piece (wire vocabulary + `apply_events` parser) is done; the still-duplicated sink semantics (edge synthesis, held re-assert after the device's `keyboard.poll()` clear, one-key-per-frame cadence, pointer merge) are NOT worth hoisting standalone — but #65's phones-as-controllers transport will make browser clients feed **player slots**, and that shared web-input feeder is the natural home for exactly this logic. Track the hoist there.

What keeps THIS issue open shrinks to the two on-glass smokes (virtual-gamepad pass on the T-Deck touchscreen; the `device_webview.feed_input` one-key-per-frame mirror), plus the optional hold-☰ progress-ring discoverability nit.

### nikola-j — 2026-10-03

Closing. Each of the three threads either shipped or was overtaken:
- **On-screen touch controls and the phone keyboard** are on the browser page: joystick, A/B and a soft-keyboard button in `firmware/web_runner/page_core.html`, gated on the cart's input hint. The in-console virtual pad was moved there on purpose (11432f60).
- **The unified input model:** a cart's manifest declares an `input` hint (`docs/moy_cart_api.md`), pinned by `tests/test_input_hint.py`. `btn(name, p)` / `players()` is the one cart API for every kind of pad (#65).
- The two on-glass smokes in the last comment exercised code that the streaming sunset deleted (dd40874d, `tests/test_streaming_sunset.py`), so they no longer apply.

The input work still open is tracked in #26 (BLE mouse and gamepad) and #83 (USB-HID).

---
_Generated by [Claude Code](https://claude.ai/code)_
