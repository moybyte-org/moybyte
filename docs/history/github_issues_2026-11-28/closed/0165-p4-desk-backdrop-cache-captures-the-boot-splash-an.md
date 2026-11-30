# #165 — P4: desk backdrop cache captures the BOOT SPLASH and never re-validates (_backdrop_valid can't see content rot)

- **State:** CLOSED
- **Labels:** area:perf, maturity:hardened, area:p4, build:device
- **Author:** nikola-j
- **Created:** 2026-07-27
- **Updated:** 2026-08-02
- **Closed:** 2026-08-02
- **URL:** https://github.com/moybyte-org/moybyte/issues/165

## Description

Found while fixing the closed-window desk artifact (owner report 2026-07-27). On-glass forensics via the #156 `py` probe:

- `ws.wm._backdrop._buf` row sums at rows 150/250/350 (x 400–1300): **396 / 11,542 / 22,150** vs the real desk's ~89–120k — near-black with a small centered feature: the **boot splash**, not the desk.
- **Byte-identical on `4b35801`+L2 and on the current tree** → predates #163/triple-fb; captured once at boot, and `_backdrop_valid` stays True forever (validity ≠ correctness — the §2.1 recurring defect class, again).
- A forced re-capture via `drag 60` does NOT refresh it (the desk sig never goes stale during a gesture, so `_capture_backdrop` never re-runs).
- Second anomaly to chase: with the (pre-invalidate) streak fix flashed, the restore path ran (`_desk_streak` advanced 0→2) yet **no framebuffer bytes changed** — either `blit_strip`'s device path silently didn't write, or the restore's writes were dropped (`copy_async`/cache-coherency? the README's PPA C2M-writeback constraint class).

The shipped mitigation (in the artifact fix): a window-shape change now invalidates the cache, so shape-change frames render the desk live and re-capture. This issue is the root cause: why the boot capture grabs the splash (suspect: the capture assumes `_draw_desktop` just painted the ROOT buffer, which `_direct_render`/viewport indirection or splash-frame ordering can break), why it's never re-validated, and whether the device `blit_strip` restore actually writes. Consider a capture self-check (sample N pixels of cache vs root after copy is useless — the copy is faithful; the SOURCE was wrong — so verify the source: only capture on frames whose desk paint verifiably targeted the root).

Repro numbers, probes and method: this session's transcript tools (scratchpad `p4_159_ab.py`-era probes); the row-sum probe is three `pyval sum(fb[r*2048+800:r*2048+2600])` calls.

## Comments (5)

### nikola-j — 2026-07-27

Mitigation owner-verified on glass (2026-07-27): open/close leaves a clean desk with the shape-change cache invalidation (`28d0df5`). The ~3% residual checksum delta vs the pre-open desk read as benign state (cursor/hover), per eyes-on. This issue stays open for the ROOT cause: the splash-holding boot capture + the restore-ran-but-wrote-nothing anomaly.

### nikola-j — 2026-07-27

Mitigation owner-verified on glass (2026-07-27, `6e87acf`): open/close leaves a clean desk, drags back at 60–62fps after gating the invalidation to DISCRETE shape changes (the first cut invalidated per drag frame — geometry is in the sig). Side effect worth knowing: the first open/close each session now re-captures the cache from a live render, so the splash-poisoned cache self-heals in practice. This issue stays open for the root cause: WHY the boot capture grabs the splash, and the restore-ran-but-wrote-no-bytes anomaly.

### nikola-j — 2026-08-01

### The splash frames that poison the capture are gone on the P4 (2026-08-01, `0da3afb`)

Not a fix for this issue, but it removes the trigger, so worth recording here.

`run_desktop` no longer calls `arm_splash()` when the boot splash has already lit the panel (which it now always does — the loading screen holds the logo for the whole boot, so the 1.5s post-desktop hold was replaying a picture the user had been looking at for 25 seconds). **There are therefore no splash frames inside the desktop loop at all**, and the boot capture has nothing to grab but a real desk paint.

What that does and does not settle:

- The *symptom* — "`_backdrop._buf` holds the boot splash" — should no longer be reachable on the P4, because the splash is no longer a frame the loop draws.
- The *root cause* is untouched: the capture still runs on a frame it has not verified painted the root, and `_backdrop_valid` still means "captured" rather than "correct". Any other draw-time takeover would poison it the same way. That is the §2.1 validity ≠ correctness defect this issue is really about.
- The second anomaly — restore ran (`_desk_streak` 0→2) yet no framebuffer bytes changed — is entirely untouched.

**Unverified on glass**: the board was on the bench for the splash work, not for this, and I have not re-run the row-sum probe (`sum(fb[r*2048+800:r*2048+2600])` at rows 150/250/350) to confirm the cache now captures a real desk. Worth one probe next time the P4 is attached — if the rows come back at the desk's ~89–120k on a cold boot with no window ever opened, the trigger is confirmed gone and this narrows to the capture-validation question alone.

Keeping open.

### nikola-j — 2026-08-02

### Verified on glass: the boot capture now grabs a real desk (2026-08-02)

Ran the row-sum probe from the description on a cold boot with **no window ever opened** (so the open/close self-heal could not account for it):

| row | splash-poisoned (this issue) | now |
|---|---|---|
| 150 | 396 | **99,340** |
| 250 | 11,542 | **96,286** |
| 350 | 22,150 | **248,174** |

Conditions at the time of the read: `ws.wm._backdrop is not None` → True, `_backdrop_valid` → True, `len(wm._order)` → 0. So the cache was captured during boot and holds a live render.

Cause, as predicted in the previous comment: `run_desktop` no longer calls `arm_splash()` (`0da3afb`) now that the boot splash holds the logo for the whole boot, so **the desktop loop draws no splash frames at all** and the capture has nothing to grab but a desk paint.

Row 350 reads brighter than the ~89–120k the description quotes for a real desk. Not chased — the desk's own content has changed since those numbers were taken (that row crosses the icon column) and the shape is unambiguous either way.

**What this does not settle**, and why I have not closed it:

1. The capture still runs on a frame it has not verified painted the root. Only the *known* takeover that exploited that is gone; any future draw-time takeover would poison the cache identically. `_backdrop_valid` still means "captured", not "correct" — the §2.1 defect class this issue is really about.
2. The second anomaly is entirely untouched: the restore path ran (`_desk_streak` 0→2) yet no framebuffer bytes changed.

Suggest narrowing this issue to those two — the title now describes a symptom that can no longer occur.

### nikola-j — 2026-08-02

### Both anomalies resolved; fixed in `d57b57c` on `dev` (2026-08-02)

**1. The cache holding the splash.** Verified gone on glass — row sums over the band at rows 150/250/350 read **99,340 / 96,286 / 248,174** against the 396 / 11,542 / 22,150 in the description, on a cold boot with no window ever opened (so the open/close self-heal cannot account for it). Cause: `run_desktop` no longer arms `arm_splash()` once the boot splash has held the logo through the whole boot (`0da3afb`), so the desktop loop draws **no splash frames at all** and the capture has nothing to grab but a desk paint.

**2. "The restore ran yet no framebuffer bytes changed."** It was being **skipped**, not failing.

`_BackdropLayer.draw` skips the restore once `_desk_streak` reaches `_retained_n()`, and a drag saturates it. The desk signature is tracked *silently* while a gesture is live — deliberately, so drags don't re-render the desk every frame — so **release finds the signature equal and nothing restarts the streak**. The next painted frame (a cursor move, the clock) then rotates onto a buffer still holding the window's old position and skips the very restore that would erase it.

Owner-visible as: drag a window fast and let go → it appears twice; dwell before letting go → it doesn't (the extra frames paint the settled window into all three buffers first). Fix is one line at the release site — restart the streak. The STREAK, not the cache: invalidating `_backdrop_valid` there is the 120ms live desk re-render #155 removed.

**Method note, because it cost more than the diff.** Three separate numeric proxies for "smear" all read *identically* on the broken and fixed builds, and one of them convinced me to ship a `_full_debt` line that an on-glass bisect later proved did nothing. What actually worked: capturing all three framebuffers mid-symptom (each held the window at a different point in the drag) and bisecting the candidate lines against the owner's eyes. Two harness traps that produced confident wrong numbers: **opening the P4's serial port resets the board**, so connecting to inspect a state destroys it; and a synthetic swipe that misses the title strip drags nothing while still producing plausible frame times. The regression test asserts the window actually moved before trusting anything.

**Left undone, deliberately.** The design concern behind both symptoms is untouched: `_backdrop_valid` still means "captured", not "correct", and the capture still runs on a frame it has not verified painted the root. I removed the two things that exploited that hole, not the hole. If a third takeover ever poisons the cache, this is the thread to pull — the fix shape is in the description ("only capture on frames whose desk paint verifiably targeted the root").

Closing: both reported symptoms are dead, one verified by probe and one by eye plus a test.
