# #73 — Layered compositor -> window-manager path (webview + One/P4 tier)

- **State:** CLOSED
- **Labels:** tracker, maturity:host, area:wm
- **Author:** nikola-j
- **Created:** 2026-07-05
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/73

## Description

## Vision

Today the compositor mutates one `DeviceCanvas` in place, and the web view
(`moy_webserver.py`/`runtime/web_view.py`) mirrors whatever's currently on it -- a
remote *mirror* of the single physical screen, not a window manager. This is the
follow-up #58 already footnotes in its "Desktop look" section: *"carts stay 320x240
(portable, upscaled), while the shell/chrome can optionally render at a higher native
resolution for a real desktop feel (bigger/multi-panel editors). That's a follow-up,
not part of the base port -- track separately once the panel is lit."* This is that
separate tracking.

Full design writeup: `docs/shell_architecture_v1.md` (§3, "A layered compositor").

## The core idea

Generalize the existing layer/scroll-engine primitive (#54, `make_layer`/`draw_layer`
-- a cart's off-screen indexed buffer window-copied into the viewport) into a
compositor that holds **N named layers** and decides which are visible and where,
instead of one mutated framebuffer. Two things become possible once that seam exists:

- **The web view can mirror more than one surface.** If the shell composites N layers
  instead of one merged bitmap, the web view has the option of shipping multiple
  layers/windows to the browser instead of one flattened frame -- that's what "the web
  view as a window manager" concretely means. Transport-side change built on a
  shell-side primitive; doesn't require rewriting `web_view.py`'s existing recorder,
  just giving it more than one recordable surface.
- **The One/P4 tier (#58) gets a real "desktop feel."** The One's 7" 1024x600
  MIPI-DSI panel, no SPI flush ceiling, and 32MB PSRAM make genuine multi-panel UI
  (bigger editors, maybe more than one visible at once) plausible in a way the
  T-Deck's 320x240 handheld screen and tighter memory don't invite. Carts stay
  320x240 (portable, upscaled) -- only the shell would ever render at native
  resolution or host more than one panel.

## Cost of introducing the seam now

Cheap: named layers + a compositor pick/blend step cost nothing per-frame on the S3
(module/object boundaries, not a runtime cost) even while only one layer is ever
*visible* there. The point is to shape the primitive now so it doesn't need
retrofitting once real P4 hardware is in hand.

## Explicitly NOT proposed here

True concurrent multi-cart execution (several carts each ticking their own
`_update`/`_draw` simultaneously) -- that's a real multitasking model (per-cart VM
state, scheduling, memory budgeting across N resident carts), a much bigger lift than
a compositor that can *display* more than one layer. Cooperative "one active cart plus
a small fixed set of resident system carts (launcher, bar)" is the honest ceiling to
design toward until real P4 numbers (RAM/CPU headroom) justify more. Sizing that is
future work, out of scope here.

## Related

- #54 -- the layer/scroll engine this builds on.
- #58 -- the P4 "One" port; its "Desktop look" section is where this concretely lands.
- #55 -- system-as-carts (the sibling direction: a shell made of privilege-scoped
  units is also the natural set of things a multi-surface compositor would eventually
  composite -- neither requires the other to ship, but they're designed with the same
  seam in mind, see `docs/shell_architecture_v1.md`).
- #41/#22 -- the existing web view transport this would extend.

## Status

EXPLORATION / OPEN. Not committing to implementation -- this is a target shape to
design toward, revisited once #58 (P4 port) has real hardware numbers or a concrete
multi-panel need shows up on the T-Deck side.

## Comments (6)

### nikola-j — 2026-07-06

Scoped by the v0.5 UX spec (`docs/shell_ux_v1.md` §3): the window-manager is the **only tier-specific layer** over an everything-is-a-process shell — single-app-fullscreen + a back-stack on the small S3, windows on the P4, viewport-fit in the webview. The retained-buffer compositor remains the mechanism beneath that (the §3 lift). Prerequisite — the logical process/app decomposition — is already built by the layers refactor (`refactor/console-layers`).

### nikola-j — 2026-07-07

Update (`f04b085`): the S3 window-manager path shipped — `runtime/wm.py` `FullscreenStackWM` (back-stack + memoized visible/draw stack + game↔system composite), and the webview gained per-WM-surface streams host-side (`web_view.py`). Still open: the retained-buffer compositor, the **P4 windowed WM** (#58), and wiring the device webview transport to the per-surface streams (the real perf lever — #76).

### nikola-j — 2026-07-08

**The windowed WM exists (2026-07-08, host-side, on the working tree — commit pending):** `runtime/wm_windowed.py` (`WindowedWM`, subclassing `FullscreenStackWM`; deliberately NOT staged into the S3 build). Picotron-model desktop per the owner's direction:

- launcher = the desktop root (full-bleed cover-crop wallpaper, spaced icon tiles with label pills, the ONE OS bar with taskbar chips); every pushed process is a window with a WM title strip (min/max/close), drag + grip-resize (apply-on-release, per-window layout-context rebuild so apps genuinely reflow);
- the picker + Editor share one "Make" window (content swap, not a second window); `ws.windowed_chrome` strips the OS right-zone + dock from in-window bars;
- **input focus decoupled from the back-stack**: click/chips move focus without popping — a playtest keeps ticking beside a focused editor (its pointer feed click-stripped), closes are surgical (`_remove_kind`), and only explicit exits end a run;
- panel THEMES (`chrome.THEMES`, Settings → THEME) tint all of it;
- works over the WEB transport: window buffers become `RecordingLayer`s (ship-once deflayers; retained windows blit by reference), game/wallpaper composites ship as one b64 `img` op, scaled `print` carries its scale — plus zero-idle-push streaming (idle desktop ≈ 2 KB/s over a VPN, measured).

Try: `python tools/simulate_desktop.py --size 1024x600 --font-scale 1 --windowed` or `tools/web_console.py` with the same flags. ~30 tests in `tests/test_wm_windowed.py`.

Still open here: true multi-cart execution (unchanged: one Player/canvas/audio — the §3.4 boundary; wifi mid-game was solved by moving wifi setup into Settings instead, spec §10), the retained-buffer compositor generalization, and the P4 device port of this tier (#58).

### nikola-j — 2026-07-20

The two-worlds redesign of this WM shipped host-side 2026-07-20 — full design + build log on #105 (comment). Headline: the desk (make world, windows) is a new stack kind and the boot home; the Library + launcher-launched games present FULLSCREEN on this tier (windows only exist above the desk); `ws.windowed_chrome` is now a world-aware property. All prior windowed contracts (one Make window, decoupled focus, surgical closes) hold inside the desk.

### nikola-j — 2026-07-31

Spun out from desktop-tier testing (2026-07-31): **#178 — the playtest window's default scale**. `_win_size("desktop")` opens at the largest integer scale that fits (1024x600/fs1 -> s=2 -> a 642x500 window, ~52% of the desktop), which is right for playing in a window but works against this tier's canonical picture — the playtest running *beside* the editor. Options recorded there; the cheapest is probably a context-sensitive default (Editor PLAY = dev-sized, desk/Library = play-sized), since `_player_view` already fits the game to whatever the window is.

### nikola-j — 2026-10-03

Closing. The path this tracked is now the shipped architecture:
- Both tiers ship: the fullscreen-stack compositor (`runtime/wm.py`, a1a48d62) and the windowed tier (`runtime/wm_windowed.py`, `WindowedWM`, f11ab94f). The windowed desk boots to the DESK, with a fullscreen play world (63f5b89a).
- The P4 tier runs the windowed WM. `device/p4_desktop.py` says: "the presentation tier is the WINDOWED WM (#73)".
- The per-surface model is `runtime/surface.py`, under the contract in `docs/surface_model_v1.md`.
- Pinned by `tests/test_wm_windowed.py`, `tests/test_two_worlds.py` and `tests/test_surface_model.py`.

The web-view clause, a browser mirroring N surfaces, died with the streaming sunset (dd40874d; #76 and #100 were closed as not planned). Running more than one cart at once stays out of scope, as it was here.

---
_Generated by [Claude Code](https://claude.ai/code)_
