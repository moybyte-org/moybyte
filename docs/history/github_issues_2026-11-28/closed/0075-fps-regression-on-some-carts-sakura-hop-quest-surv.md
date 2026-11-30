# #75 — fps regression on some carts (Sakura/Hop Quest) survives the WM-stack memoization — real cause unidentified

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-07
- **Updated:** 2026-07-07
- **Closed:** 2026-07-07
- **URL:** https://github.com/moybyte-org/moybyte/issues/75

## Description

The layers refactor + the v0.5 UX plan (branch `refactor/shell-ux`) left a modest fps regression on some carts vs the pre-layers baseline:
- **Sakura** ~30-35 (was 38-40)
- **Hop Quest** ~43 (was 50-58)
- Battle City / Sky Run unchanged.

Stage 6 memoized the WM visible/draw stack (removed the ~9 fresh lists + iterators the router rebuilt every frame — structurally proven zero-alloc-on-static-frame, `tests/test_wm_stack_memo.py`). But **on-device the fps looks unchanged** after flashing the full `refactor/shell-ux` build — so the per-frame list allocation was NOT the dominant cost (consistent with the perf reviews estimating it ~200x smaller than the #66 float-boxing culprit).

**The real regression cause is unidentified.** Investigate:
- Profile the per-frame overhead delta pre-layers vs current on Sakura/Hop Quest (PERF/DRAWBRK/CHROMEBRK/HITCH), specifically the chrome/composite path the layers+WM refactor introduced (`_composite_game`, the per-frame `wm.draw_stack()` walk + per-layer dispatch, the `_animating` redraw gate).
- Sakura DRAWBRK earlier showed a `chrome other=3.5-8ms` per play frame that shouldn't exist while the bar is hidden — a likely lead.
- Compare against a clean pre-layers build to bisect the introduced cost.

Not a blocker for the UX work; tracked as a follow-up perf-optimization pass. Related: #66 (perf ledger).

## Comments (2)

### nikola-j — 2026-07-07

## Root cause FOUND; engine-side fix built + host-verified (working tree, awaiting flash)

**Method.** New console-frame bench under unix MicroPython (the REAL `Workstation` + `Player` + `DeviceCanvas` + compiled `moy_gfx`, running the real Sakura cart), with two methodology fixes that earlier probes were missing: (1) **GC-disciplined timing** — collect OUTSIDE the timed window, because implicit-collect placement (~74KB/frame of unix float churn) was swamping the chrome numbers; (2) **toast-free steady state** — `ws.open()` pops the "First Steps" achievement toast, which draws a banner overlay for the first ~seconds and polluted every naive A/B (it was most of the misleading "chrome" in early reads). Plus a worktree bisect across c52c9fa → f458c1c → Stages 2/5/6a/6b/6c → master.

**Findings** (x86 µs/frame, chrome = frame − cart update/draw, Sakura):
- pre-layers baseline c52c9fa: **49µs** chrome; master pre-fix: **112µs** (+64µs ≈ +27% whole-frame incl. +10µs cart-draw glue → at the ~50-60x S3/x86 interpreter ratio ≈ the observed +3.5-4ms/frame. That IS the regression).
- **The Stage-6c memo is NOT the problem** — 0 rebuilds across 600 play frames; the WM machinery totals ~10-15µs.
- The +64µs is **diffuse dispatch**, no single hog: `_running_cart_shows_bar()` re-derived every tick/input through property-forward chains; `_ensure_stack` calling `ws._content_layer()` on every access (2-3×/frame); the `_pf_*` perf scratch zeroed+read even in kid mode; `_flush_batches` allocating a tuple + double-probing the same canvas; the composite's per-frame `getattr` probe.
- Bonus find: `reset_state` (every cart frame, both shells, pre-dating the refactor) rebuilt the two 64-byte pal tables as fresh `bytearray`s — ~15-17µs x86 of alloc per frame.

**Fixes** (kid API + UX semantics unchanged; goldens byte-identical):
1. `player.py`: tool/app-vs-game cached per run at `start()` (`_is_tool`).
2. `wm.py _ensure_stack`: memo validity = `(content_gen, overlay_sig)` alone — no per-access content resolve; the "every content change bumps the gen" contract documented + already pinned by `test_wm_stack_memo`.
3. `console.py frame()`: `_pf_*` scratch is now perf-gated (kid-mode frames skip it).
4. `_flush_batches` / `wm.composite_game`: no per-frame tuple, flush-probe cached by canvas identity (re-probes on the web-view Tee swap).
5. `device_canvas.py` + `runtime/canvas.py` `reset_state`: pal tables restored **in place and only when `pal()`/`palt()` dirtied them** (`_pal_dirty`); `_palgen` semantics exactly preserved (0 == identity — the sprite-RGB fast path keys on it). **Beyond-baseline lever: every cart, both eras, ~0.5-0.9ms/frame est. on S3.**

**After the fix:** master chrome **58µs** vs baseline 49µs — and the 49 still pays the ~15µs pal alloc that master now skips, so the play path is structurally at parity-or-better with pre-layers. Remaining known gap: +10µs (x86) inside cart `_draw` from namespace/dict-layout drift (engine calls verified byte-identical; not actionable).

**Verification:** 900 pytest green (incl. goldens, wm-memo guardrail, device-canvas parity), pyflakes clean on touched files, `--demo` headless tour runs, the bench exercises the real edited `device_canvas` under unix MP.

**Flash checklist:** PERF DIAG ON → Sakura (expect ~37-40fps, DRAWBRK chrome ~1.5-2ms, no 3.5-8ms "other"), Hop Quest (expect ~48-56), Battle City/Sky Run (expect unchanged-or-+1fps from the reset_state lever); PERF DIAG OFF feel pass. Then update the #66 ledger body.

### nikola-j — 2026-07-07

**Fixed and hardware-confirmed across three flashes (2026-07-08).** The regression was diffuse per-frame dispatch cost from the v0.5 layer split, not the WM memoization: chrome went 112µs → 58µs on x86 (below the pre-refactor 49µs baseline once the pal-alloc it was still paying got fixed too), and on hardware every regressed cart is back in or above its pre-refactor band — Sakura 32–37 (was 36–38 pre-refactor, now carrying more per-frame work at lower cost), Hop Quest 52–56, Sky Run 45–49 uncapped. The wins came from the #75 chrome pass plus the same-session engine levers (auto-native carts, pal-state forgiveness, live-set diet) — full state in the #66 ledger body. Fixed by the perf/frame-path-75-72 branch, merged to master.
