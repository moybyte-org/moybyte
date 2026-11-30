# #178 — Desktop: let the playtest window's scale be chosen (default is play-sized, too big for dev)

- **State:** CLOSED
- **Labels:** maturity:idea, area:editor, area:wm
- **Author:** nikola-j
- **Created:** 2026-07-31
- **Updated:** 2026-08-01
- **Closed:** 2026-08-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/178

## Description

## What

The playtest window opens at the **largest integer scale that fits the desktop**,
with no way to choose otherwise. `WindowedWM._win_size` (`key == "desktop"`):

```python
s = max(1, min((full.w - 24) // canvas.w,
               (full.h - 24 - th - bar_h) // canvas.h))
return (canvas.w * s + 2, canvas.h * s + 2 + th)
```

At 1024x600 / font 1 that is **s=2 -> a 642x500 window**, i.e. ~52% of the
desktop area (measured 2026-07-31). `_player_view` then fits the game to
whatever the window is, so a manual grip-resize does change the scale -- but the
DEFAULT is always "as big as fits", and it is re-derived every time the window is
created.

Owner framing: *"current is good for playing but too big for dev"* -- when the
playtest is opened from the Editor's PLAY, the window covers the code you are
iterating on, and you must resize it by hand on every run.

## Why it bites

The desk world's whole point is the playtest running BESIDE the editor (spec
`shell_ux_v1.md` §3's canonical picture: "the editor stays VISIBLE beneath a
playtest"). A default that eats half the desktop works against that for the exact
workflow it was designed for, while being right for someone who just wants to
play in a window.

## Options (not yet decided)

1. **Context-sensitive default** -- PLAY from the Editor is a DEV action (open
   small, e.g. 1x, beside the code); running from the desk/Library is a PLAY
   action (open at the current fit-largest). Zero new UI, and it matches what
   the two entry points already mean. Probably the cheapest good answer.
2. **Remember the size per project** -- the kid resizes once and it sticks
   (config.json or the project's workspace state). Composes with (1) as the
   override.
3. **An explicit scale picker** -- 1x / 2x / 3x / FIT on the player window's
   title strip or the ≡ menu. Most discoverable, most UI.

## Notes for whoever picks this up

* `_player_view` already fits the game to the window, so nothing new is needed
  for the RENDERING side -- this is purely about the default size (and, for
  option 3, a chosen scale overriding the fit).
* A cart-declared `view(w, h)` scales its own region here (celeste's 128x128
  fills at 4x, not the container's 2x), so a scale picker must act on the
  DECLARED surface, not a hardcoded 320x240.
* The game window has no minimise by design (hiding a game would silently pause
  it), so "get it out of the way" currently means resize or close.
* Windowed presentation only; the fullscreen tiers and the play world are
  unaffected (`game_is_fullscreen()`).

Tier context: #73 (windowed WM / desktop look), #105 (two worlds).

## Comments (3)

### nikola-j — 2026-07-31

**Option 1 (context-sensitive default) shipped** — owner-directed: *"editor play should be small"*.

`run(cart)` stays ONE verb; what changed is that the windowed tier now reads **why** it was called. `Workstation.run` already records the caller, so it stamps an intent before the push that creates the window:

- **Editor PLAY → `"dev"`** — the playtest opens at **1× of the cart canvas**, parked in the desktop's **bottom-right corner** (centered, a small window lands squarely on the code column it is meant to sit beside).
- **desk / Library run → `"play"`** — unchanged: as big as the desktop fits.

Measured at the browser desktop geometry (1024×600, font 1×), host and wasm identical:

| launch | window rect | game scale | share of desktop |
|---|---|---|---|
| desk run | `(191, 50, 642, 500)` | 2× | ~52% |
| Editor PLAY | `(694, 332, 322, 260)` | 1× | ~14% |

(the editor window beneath is `(64, 34, 896, 540)`)

Details worth knowing:

- **Read once, at window creation.** A window the kid has since resized is never re-sized under them, and re-running from the same place keeps the same default.
- **Both scales floor at 1×**, so a desktop only just big enough for the windowed tier behaves exactly as before. `_player_scale(full, fs, dev)` derives the dev scale by fitting a *corner* of the desktop (⅖ w × ½ h) instead of the whole thing, so it also does the right thing on a 1920-wide desk (dev 2×, play 4×) rather than hard-coding 1×.
- **`FullscreenStackWM.set_play_intent` is a documented no-op** — a cart owns the whole screen there, so there is no window whose size could vary.
- **A cart-declared `view(w, h)` is respected as before** (`_player_view` fits the declared source into whatever the window is) — but note a 128×128 cart in a dev-sized window gets no upscale, because 2× of 128 exceeds the 240-tall content box. That is the small window doing its job; the grip resizes it.

Code: `WindowedWM.set_play_intent` / `_player_scale` / `_win_size` / `_make_window` (`runtime/wm_windowed.py`), `Workstation.run` (`runtime/console.py`), no-op override in `runtime/wm.py`. Tests: `test_editor_playtest_opens_smaller_than_a_desk_run` + `test_dev_playtest_floors_at_one_on_a_small_desktop` (`tests/test_wm_windowed.py`); `test_view_scales_the_windowed_player_too` now launches from the desk, with the reason recorded inline. Full suite green (1897), wasm harness sweep green, and verified in the wasm console itself (the numbers above come from both).

Spec: `docs/shell_ux_v1.md` §3 gained a status note.

**Keeping this open** for what was *not* built: option 2 (remember the size per project) and option 3 (an explicit 1×/2×/3×/FIT picker). The default now matches the two entry points, so the pressure for a chooser is much lower — but a kid who wants a big playtest from the Editor still resizes on every run.

### nikola-j — 2026-07-31

**Simplified (owner call: KISS, "we won't have adaptable sizes").** The dev playtest is now **1× on every desktop**, full stop — the corner-fitting derivation (⅖w × ½h, which would have given 2× on a 1920-wide desk) is gone, and with it the `_player_scale` helper: the whole rule is two lines inside `_win_size`.

Rationale recorded in the code: *"PLAY from the editor gives me a small window in the corner"* is a rule you learn once, where a screen-relative size would be a different window on every machine — for no benefit the resize grip doesn't already give.

Nothing else moved: play runs still open as big as the desktop fits, the size is still read once at window creation, the placement is still bottom-right, and the measured rects at 1024×600/1× are unchanged (`(694, 332, 322, 260)` dev vs `(191, 50, 642, 500)` play — re-verified in the rebuilt wasm console). The test now pins the stronger property — the dev window is byte-identical at 640×480, 1024×600 and 1440×900, while the play window grows — replacing the old floors-at-1× check. Full suite green (1897).

### nikola-j — 2026-08-01

## Shipped — closing

Resolved the simplest way rather than the configurable one, on the owner's call (*"lets kiss, we wont have adaptable sizes"*): a dev playtest is **one size on every desktop — native cart pixels, 1×** — and a play-world run keeps the fit-the-desktop scale it always had.

`WindowedWM._win_size`, the block this issue quotes:

```python
s = (1 if self._play_intent == "dev" else
     max(1, min((full.w - 24) // self.ws.canvas.w,
                (full.h - 24 - th - self._bar_h()) // self.ws.canvas.h)))
```

The intent is stamped by `console.run()` before `wm.goto("desktop")`, so it follows *who started the run* rather than a setting: Editor PLAY → `dev`, launcher → `play`. `FullscreenStackWM.set_play_intent` is a documented no-op — the small tiers have no windows to size.

The dev window is also parked bottom-right instead of centre-cascade, so it stops landing on the code you are iterating on — which was the actual complaint behind the sizing one (§3's canonical picture: the editor stays visible beneath a playtest).

No preference, no stepper, no persistence. If "as big as fits" turns out to be wanted from the Editor too, the grip still resizes it and `_player_view` still fits the game to whatever the window is.
