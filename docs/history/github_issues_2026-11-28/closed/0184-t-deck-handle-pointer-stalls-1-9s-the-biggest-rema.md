# #184 — T-Deck: handle_pointer stalls ~1.9s — the biggest remaining hitch, and no stage timer names it

- **State:** CLOSED
- **Labels:** area:perf, area:input, maturity:prototype, area:tdeck, build:device
- **Author:** nikola-j
- **Created:** 2026-08-01
- **Updated:** 2026-08-04
- **Closed:** 2026-08-04
- **URL:** https://github.com/moybyte-org/moybyte/issues/184

## Description

**Measured on glass 2026-08-01, T-Deck**, while verifying the #183 fix. With the editor's quadratic diff gone and the commit down to ~850ms of SD (#154), **this is now the biggest single stall on the device** — bigger than the save it was hiding behind:

```
HITCH frame=2198ms kbd=0 inp=0 sb=1 ws=2044 diag=33 web=0 ... ws(hi=0 hp=1925 frm=119)
HITCH frame=2027ms kbd=0 inp=1 sb=0 ws=1990 diag=36 web=0 ... ws(hi=0 hp=1862 frm=128)
HITCH frame=2020ms kbd=0 inp=1 sb=0 ws=1901 diag=0  web=1 ... ws(hi=0 hp=1762 frm=139)
HITCH frame=2048ms kbd=0 inp=1 sb=0 ws=1894 diag=33 web=0 ... ws(hi=0 hp=1735 frm=159)
HITCH frame=1843ms kbd=0 inp=1 sb=0 ws=1840 diag=0  web=0 ... ws(hi=0 hp=1705 frm=135)
HITCH frame=1354ms kbd=0 inp=0 sb=1 ws=1350 diag=0  web=1 ... ws(hi=0 hp=1059 frm=291)
```

`hp` is `Workstation.handle_pointer()` — the console's cursor-hover + click routing. **1.7–1.9 seconds of it.**

## What it is not

- **Not the touch hardware.** `inp` (trackball + touch read + pointer update) is **0–1ms** on every one of these frames. The #69 poller owns the I2C and is doing its job; this is console-side work happening after the read.
- **Not drawing.** `frm` (the whole of `ws.frame()`, i.e. logic + render + chrome + flush) is 119–291ms on the same frames.
- **Not the SD commit.** The SD bracket (`SD > sync` / `SD < op`, `moy_runtime.SD_TRACE`) shows only ~170ms of SD activity around these frames, and the `COMMIT` line accounts for its own ~850ms separately.

So a pointer event is triggering something expensive that no current stage timer names.

## The strong correlation, and its one exception

Five of the six spikes fall inside a 7-second window in which the open cart was **crash-looping**:

```
78.5  cart error NameError: name 'aaaaaaaaaaaaa' isn't defined
      ... 7 cart errors between 78.5 and 85.6 ...
85.6  cart error NameError: name 'aaaaaaaaaaaaa' isn't defined
```

(garbage typed into Brick Siege's `main.py` during the #183 repro, so PLAY threw every time). The spikes land at 78.8 / 81.1 / 83.4 / 85.7 / 87.9 — roughly one per crash, ~2.3s apart. That points at the **crash-to-code throw** (`ws._crash_to_code`: exit the run into the Editor's Code tab, caret on the crashing line, error popup) being re-entered per crash and costing ~2s each.

**But one spike (`hp=1059` at 45.7s) happened before any crash**, so "crash-to-code is the whole story" is not established. It may be two things, or one thing that crash-to-code merely triggers often.

## How to look

`hp` is one lump, exactly as `ws` was before #183 — and splitting that lump is what turned a 37-second mystery into a function name in a single run. Same move here: time the stages inside `handle_pointer` (hit-test / layer dispatch / the app verb it lands on / any re-entry into run/exit) and print above a threshold under `perf_capture`, then reproduce by (a) making a cart crash on PLAY and (b) tapping around the editor with a healthy cart, to separate the two populations.

Reproduce with: Make → Brick Siege → Code, type something that will not compile at runtime (e.g. a bare undefined name in `_draw`), PLAY, and let it crash a few times; watch `HITCH ... ws(hi/hp/frm)` on serial with PERF DIAG on.

Related: #183 (where this surfaced), #154 (the other half of the editor's stall), #74 (touch stalls — *not* this, `inp` is clean here).

## Comments (2)

### nikola-j — 2026-08-03

**Named on glass 2026-08-02 (the hp/hi split built for this issue).** The stall is not routing overhead — `handle_pointer` synchronously runs **whole app transitions inside the tap handler**. The fingerprint from the instrumented session:

- `worst=1963/2441ms@code` immediately after `cart error ...` — the crash-to-code throw (run exits into the Editor with the caret placed) executes inside the pointer walk.
- `worst=1131-1631ms@launcher` immediately after `RUNSTART` — a launcher tap's cart start (workspace open + compile + exec + first-world build) runs inside the click that claimed it. Confirmed again 2026-08-03: `frame=2311ms ... hp(worst=1533.9@launcher)` on the tap that started Brick Siege.
- `pre` is 0.3-1.5ms and `worst≈tot≈hp` on every sample — there is no hidden cost; it is one layer's `handle_pointer` doing the whole transition.

So the fix is structural, not a walk optimization: the tap handler should *schedule* the transition (set a pending-open the frame loop executes after this frame presents — ideally behind a pressed-state/spinner paint) instead of running start/commit synchronously. The 2026-08-03 steady-state work (#66) does not touch this; the idle fast-path added there skips the walk only on eventless frames and is irrelevant to tap frames.

Also relevant while measuring this: the `_pf_*` zeroing bug (fixed 2026-08-03) made launcher HITCH lines carry the previous cart frame's logic/render values — any pre-fix attribution around these stalls should be re-read with that in mind.

### nikola-j — 2026-08-04

**Fixed on glass 2026-08-04** (`a86cdcf`), with the structural fix this issue asked for: the tap handlers no longer run transitions at all.

Every heavy tap site now **schedules** its transition (`ws.defer(fn)`): the tap frame paints a LOADING toast + the moved selection, `comp.flush()` inside `frame()` PRESENTS it, and the queued transition runs at that same frame's tail. So the 1-2s a cart start costs still happens (it costs what it costs), but it happens behind a live acknowledgment frame the panel retains for the whole stall -- not behind a frozen stale shelf, and not inside `handle_pointer`.

Deferred sites: the launcher grid tap / PLAY-CHANGE chips / key-run, the picker (pick + "+ New"), Editor PLAY from every tab (the commit+compile+exec bundle), CHANGE, and the crash-frame run slot -- which is the crash-loop population this issue fingerprinted (`worst=1963/2441ms@code`).

Evidence from the first on-glass session with the fix:

- `DEFER ms=1078 fn=launch_selected` -- the start, named by its own diag line, running behind the paint.
- The HITCH log's `hp` column stays at 0-2ms for the whole session. The old signature (`hp worst=1533-2441ms@launcher/@code`) is gone; the worst pointer walk all session was 108ms on a Settings tap -- a different, far smaller population.

Host semantics: `ConsoleDriver.click()` (the tests/scripts tap verb) drains the queue at its release pass, honoring its "the tap completes within this frame() call" contract; real mouse/touch input rides the normal frame cadence. Pinned by `tests/test_desktop_shell.py::test_tap_schedules_the_run_behind_a_loading_paint`: after the tap the state has NOT transitioned; after one `frame()` the state has transitioned while the canvas still holds the LOADING frame -- exactly what the glass shows during the stall.
