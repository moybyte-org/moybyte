# #156 — On-glass test harness: drive the P4 console over serial (swipe/state/py) + a pytest suite

- **State:** CLOSED
- **Labels:** area:tooling, area:p4, maturity:device, build:device
- **Author:** nikola-j
- **Created:** 2026-07-25
- **Updated:** 2026-09-26
- **Closed:** 2026-08-02
- **URL:** https://github.com/moybyte-org/moybyte/issues/156

## Description

Built 2026-07-25 to answer "is there any way to set up automated tests on the P4 so each menu, option, scroll can be tested?" (owner ask). Shipped and used the same session — it found and then verified all three of that session's bug fixes.

## What it is

**Device half** — serial dev commands in `firmware/esp32_p4_wifi6_touch_lcd_7b/modules/moy_runtime.py` (the CH343 REPL stays alive under the desktop, so complete lines piped to the port drive the real UI). Added to the existing `tap`/`run`/`open`/`drag`/`diag`/`skip`/`gov`/`union`/`cache` set:

- **`swipe x0 y0 x1 y1 [frames]`** — a synthetic touch gesture through the SAME pointer feed as the glass: press edge at the start, interpolated held samples, a real release at the end (so `DragTap`/`ScrollRegion` see a genuine gesture and fling velocity survives).
- **`state`** — a one-line JSON snapshot: world/desk, window stack + per-window rects, focus, the Settings scroll model (`set_top`/offset/view/content/row geometry), live wifi status, the Appearance cart's identity, and every registered system app's claim count. This is what assertions read — console state, not pixels.
- **`open appearance|wifi`** (plus the existing settings/picker) — `open appearance` prints `open_app`'s boolean, so a silent claim failure is *visible*.
- **`py <code>`** — eval/exec one line against the live console between frames (`ws`/`wm`/`pointer`/`comp`/`game` in scope). This is what made the session's profiling possible: wrap a draw verb, time a commit, count `rect` calls.

**Host half** — `tools/p4_autotest.py`:
- `P4Board` — a reusable pyserial driver (RTS-pulse reset + boot wait, command/echo plumbing, `state()`, `swipe()`, `settings_geometry()` which converts a state snapshot into screen-space row coordinates).
- `python tools/p4_autotest.py [--port /dev/ttyACM0]` — a standalone PASS/FAIL tour.

**The suite** — `tests/test_p4_on_glass.py`, gated on `MOYBYTE_P4_PORT` so the normal host run never needs hardware:

```bash
MOYBYTE_P4_PORT=/dev/ttyACM0 .venv/bin/python -m pytest tests/test_p4_on_glass.py -v
```

10 tests, ~44s: boots to the desk, wifi status readable, the Appearance cart is claimed, every system app claims exactly one cart, Settings opens as a window, a swipe scrolls its rows, the scroll survives the release, Appearance opens, the picker opens, PERF lines flow. One board reset per module; tests share the session and run in file order (an on-glass tour, not isolated units), and the board is left freshly booted on the desk for a human.

## Gotchas worth knowing

- **Wait for `REMOTE drag done` / `REMOTE swipe done`** before the next command — a `drag 240` runs 10–24s, and a command sent mid-gesture measures with the script still feeding the pointer.
- PERF's `wmr/wmw/wms` are last-sample values that go **stale** when their pass stops running; a constant repeated value means "not running", not "0ms".
- After `open picker`, allow ~10s on a first open at a new size (cover pop-in, #155) before measuring anything.
- Look app carts up by **title**, never folder name — the device seeds from the title slug, the host copies the source folder (that mismatch WAS the Appearance bug).

## Worth doing next

- Port the device half to the T-Deck — blocked on that board's USB-CDC RX being dead under the desktop (recorded in CLAUDE.md); it would need the fork's CDC RX fixed first, or an alternate channel (web view / BLE).
- Extend coverage: the Editor tab ladder, Files/Paint/Writer, the fullscreen Library, run-and-exit round trips.
- A screenshot verb (framebuffer → serial/PNG) would let the suite assert on pixels, not just state.

## Comments (2)

### nikola-j — 2026-08-02

Closing: the deliverable shipped and is in daily use.

It carried today's OTA work on the P4 — `swipe`/`state`/`py` drove the install, the reboot, the rollback and the verdict checks, and the suite grew three tests off the back of it (`test_the_rollback_confirm_comes_from_the_frame_loop`, `test_a_pending_marker_becomes_a_verdict_on_this_board`, plus the verifier ones). 22 tests, ~100s.

It also caught a bug I would otherwise have shipped: gating the OTA confirm on 120 *painted* frames. `py ws._frames_drawn` reported **1 painted frame six seconds after boot** — the console repaints only when something changes — so that gate would have rolled back every update nobody happened to be touching. That is exactly the class of thing no host test can tell you.

The three follow-ups in the body are separate work, not remaining scope here:

- **Port the device half to the T-Deck** — still blocked on that board's USB-CDC RX being dead under the desktop. Today's T-Deck OTA pass had to be owner-driven on the glass with me reading TX only, which is precisely the gap.
- **Extend coverage** (Editor tabs, Files/Paint/Writer, the Library, run-and-exit).
- **A screenshot verb** so the suite can assert on pixels. Worth noting the web runner's `pageshot.mjs`/`browsershot.mjs` proved that point on the other tier — a misplaced chip was invisible in a frame dump and obvious in a screenshot. The same is true here.

Open a fresh issue for any of those if they become the next thing.

### nikola-j — 2026-09-26

**A long `py` line can be corrupted when the Waveshare P4 collects while it arrives (2026-09-26).** The board's UART takes `py` lines through a 256-byte buffer with no flow control and no recovery. Measured: 0 of 15 long lines corrupted on a fresh boot, 1 of 15 after one run of the Jet showcase cart, whose first run leaves the live Python heap about 90 KB bigger (steady across runs, not a leak) and stretches a full collection from about 72 to 95 ms. The longest line in the suite, the OTA test's 512-character junk signature, then failed with `SyntaxError` on full runs. moybyte b9a3e6e orders the suite so that test runs before the showcase floors; the fragility itself is older and still there: a long line has no retry if the board stalls mid-line.
