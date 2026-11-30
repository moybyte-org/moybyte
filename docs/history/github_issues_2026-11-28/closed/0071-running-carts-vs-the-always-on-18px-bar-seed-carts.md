# #71 — Running carts vs the always-on 18px bar: seed carts draw hidden HUDs today; decide the fullscreen contract (Player = fullscreen)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-04
- **Updated:** 2026-07-29
- **Closed:** 2026-07-07
- **URL:** https://github.com/moybyte-org/moybyte/issues/71

## Description

## Problem (a real bug today)

While a cart runs, the console draws the unified 18px top bar (#46) OVER rows 0–17 of the cart's canvas (`_render_cart_bar` → `blit_strip(strip, 0, 0)`, `_STATUS_H = 18`). But the cart contract (docs, moybyte-org/moybyte#39, moybyte-org/moybyte#64) says a cart owns a 320×240 canvas. These seed carts draw HUD in the hidden band **today** — invisible on both host and device:

- `star_catcher` — SCORE text (y=8) + the hearts row (y=9)
- `battle_city` — sidebar "BATTLE" title (y=6)
- `tap_red` — "TAP THE RED" banner (y=8) + color swatches (y=10)
- `pet` — the "PET: <word>" status line (y=10)
- `tiny_runner` — the "UP=JUMP" hint (y=8)

(`letter_blitz` had the same bug — its FIND panel, i.e. THE teaching cue, sat at y=2 under the bar — and was fixed in v6 by moving its HUD below the bar. But that hardcodes the bar height into a cart, which is the wrong long-term contract too.)

## The contract question

If the bar permanently owns 18px, the real play area is 320×**222** — smaller than the documented 320×240 and quietly out of step with the moybyte-org/moybyte#64 "canvas contract" framing. And on a **Player** (a dedicated game device), a running cart should own the FULL panel — fullscreen, no chrome.

## Options

1. **Auto-hide the bar while a cart runs** (leaning this way): the bar slides away once a cart starts; a deliberate gesture summons it (tap/swipe at the top edge, or the HOME key). Carts truly get 320×240 on every tier, the Player is fullscreen by construction, and it matches the TIC-80/Picotron feel of "the game owns the screen". Needs: a kid-discoverable summon gesture, and the pointer hit-test change (top-edge taps go to the cart while the bar is hidden, minus the summon zone).
2. **Keep the bar + a documented safe area**: add a `SAFE_Y` (or `bar_h()`) API; carts place their HUD adaptively and a bar-less tier reports 0. Smaller console change, but every cart author must know about it, and the play area silently differs per tier — the contract splits.
3. **Status quo + fix the carts** (move HUDs below y=18): cheapest today, but bakes the bar into cart pixels forever; a fullscreen Player would show a dead 18px band at the top of every cart.

## Immediate sub-task (whichever option wins)

Fix the five seed carts' hidden HUDs — they are broken *now*. Trivial to move below y=18 today and re-adjust if option 1 lands. Bump each manifest `version` so seeded devices pick the fix up (#47).

Relates: moybyte-org/moybyte#46 (unified top bar, closed), moybyte-org/moybyte#39 (fixed 320×240 game viewport / portability), moybyte-org/moybyte#64 (Player-conformance / the canvas contract).

## Comments (5)

### nikola-j — 2026-07-04

**Option 4 (proposed): split the contract into NORMAL vs DEV mode.**

- **Normal (play) mode — the contract:** a running cart owns the full 320×240 panel on every tier, no chrome. The bar is summoned by a deliberate gesture / HOME. This is what a kid (and the Player) always gets; it fully resolves the "game is smaller than documented" problem because chrome is never part of the play contract.
- **Dev mode — chrome around a scaled viewport:** a top bar AND a right sidebar, with the cart composited as an integer-scaled viewport in the remaining space. The right bar is where dev affordances live: live perf numbers (#66 diagnostics: PERF/DRAWBRK…), draw-call count, cart title+version, EDIT/CODE shortcuts, maybe a log tail. This also gives moybyte-org/moybyte#64's Player-conformance telemetry a natural home.

**Engineering notes:**

- The two-domain seam (#39) already does the hard part: `sys_size > game` composites the game as a fixed-aspect, integer-scaled, centered viewport with pointer translation (`_viewport()` / `_game_xy()`). Dev mode = that seam + a right-bar strip, largest integer scale that fits.
- **Constraint — the exact-320×240 panel (Zero/Player/T-Deck):** the cart cannot integer-scale below 1×, and fractional downscaling of indexed pixel art produces uneven pixels. So true side-by-side dev chrome only exists where there are spare pixels: the host window (`--size`), the web view, and the One's larger panel (#58). On the small panel, dev mode degrades to overlay chrome (today's bar) over the fullscreen cart — acceptable, since dev mode is opt-in.
- Mode switch: a Settings toggle (persisted) and/or hold-HOME while a cart runs. Default is NORMAL everywhere; dev mode is something you deliberately enter.

Under this option the immediate sub-task stays the same (the five seed carts' HUDs must move out of rows 0–17 regardless — in normal mode there is no bar, so a y=8 HUD becomes *visible*, which is another point in favor: fixing the carts and shipping auto-hide/normal mode are independent).

### nikola-j — 2026-07-04

**Decision + implementation (on `worktree-letter-blitz-cart`): auto-hide, chrome = the pause menu.**

A running cart now owns the FULL 320×240 on every tier — the bar draws only in the **pause menu** and on the crash panel (so EDIT/CODE stay reachable after an error).

- **Pause**: HOME (`q` on the T-Deck — it used to hard-exit the cart; now the first press pauses) or the web page's new ☰ on-screen button (phones previously had no way to pause at all). While paused the cart is frozen (`_update`/`_draw` skipped, canvas retains the frame, mixer keeps ticking so notes decay), the bar + a "PAUSED - TAP TO PLAY" pill draw on top, and the paused screen is *static* — the moybyte-org/moybyte#44 redraw gate skips it entirely, so an idle paused game costs ~0 CPU/flush.
- **Resume**: tap anywhere outside the chrome (the resume tap is swallowed, never leaks into the cart as a game tap), or A/run.
- **Exit**: HOME again from the pause menu → launcher. ≡/EDIT/PAINT/MAP/BLOCKS/settings all live in the pause menu, same rects as before.
- The five seed carts with HUDs in rows 0–17 (star_catcher, battle_city, tap_red, pet, tiny_runner) are **fixed by construction**: nothing covers those rows during play anymore. The pause bar briefly covers them over a *frozen* frame, which is fine.
- Docs updated (`docs/moy_cart_api.md`: "a running cart owns the FULL canvas — don't reserve rows for system chrome") + the in-repo agent notes. Tests: bar/sysmenu/editor-open tests now drive the paused state; new `test_cart_pause_menu_freezes_and_resumes` covers pause/freeze/resume/exit. 753 pass.

Option 2 (`SAFE_Y`) and option 3 (move cart HUDs) are dead; option 4's dev-mode chrome (top + right bar around a scaled viewport on big panels) remains a natural follow-up on top of this, since pause proves the chrome-over-frozen-cart flow.

Still needs an on-device sanity pass (the q→pause flow on the T-Deck keyboard + a pause/resume cycle) before closing.

### nikola-j — 2026-07-04

Pause-key amendment (9027d03), owner-driven: typing carts (Letter Blitz) need every letter, so the typed-ASCII q/e→home/stop aliases are removed and **BACKSPACE is the pause key** — wired at the Workstation for text-mode carts of manifest type "game" (a text-mode TOOL like the wifi password field keeps backspace as delete), while raw-matrix mode keeps the physical q key as HOME for d-pad carts. Web page ☰ unchanged; its h→HOME shortcut removed (stole the letter in the browser). Docs + a console-level test cover the matrix.

### nikola-j — 2026-07-06

**Resolved by the v0.5 UX exit model** (`docs/shell_ux_v1.md` §5, §9): the bar HIDES entirely during fullscreen play — a running game owns the whole 320×240 and every key, so the bar no longer steals space or keys. Exit is taskbar-context-dependent: taskbar-apps exit via a tap-X (so BACKSPACE stays a plain key — the text-mode/wifi special case disappears), games exit via hold-BACKSPACE (a quick tap still reaches the game). The whole "always-on bar vs running carts" tension is dissolved, and the seed-cart HUD-overlap concern goes away because carts run bar-less. Close once the model ships.

### nikola-j — 2026-07-07

Resolved + shipped in the v0.5 shell (merged to master, `f04b085`). The always-on bar no longer fights running carts: a game runs fullscreen with no chrome (exit = hold-BACKSPACE), tools/apps run with a minimal bar (exit = context-X), and text-mode games provide their own exit via the new `quit()` cart verb. The whole moybyte-org/moybyte#71 pause machinery was retired. Closing.
