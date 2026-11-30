# #74 — GT911 touch I2C stalls up to 1.35s+ -- NOT fixed by the #69 keyboard poller/GIL fix

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-05
- **Updated:** 2026-07-13
- **Closed:** 2026-07-13
- **URL:** https://github.com/moybyte-org/moybyte/issues/74

## Description

## What #69 fixed, and what it didn't

#69's input-poller thread (`moybyte.input.InputPoller`) + the `esp32_i2c_gil_release.patch` moved every I2C0 transaction -- keyboard **and** touch reads -- off the render thread onto a dedicated poller thread, so a slow transaction no longer stalls a frame. Confirmed on hardware for the keyboard: `HITCH kbd=` pins at 0-1ms all session even while `I2CSTAT kbd(...max=167.7ms...)` climbs into the hundreds of ms -- the stall is isolated exactly as designed.

**Touch is a different story.** Same session, same log:

```
I2CSTAT kbd(n=282 max=22.2ms ... to=0) touch(n=282 max=1354.9ms >5=33 >20=2)
...
I2CSTAT kbd(n=8631 max=167.7ms ...) touch(n=8631 max=1354.9ms >5=1895 >20=830)
```

- `touch max=1354.9ms` (**1.35 seconds**) is set in the *very first* I2CSTAT sample (~7s into boot) and never changes for the rest of the ~230-second session -- one single catastrophic stall, not a climbing ceiling like kbd's.
- `>20ms` count climbs continuously and much faster than kbd's: 2 -> 830 over the session (kbd: 1 -> ~240 in the same window) -- touch is stalling >20ms far more often than the keyboard is.
- This is off the render path too (isolated by the same poller thread), so it hasn't shown up as a felt hitch yet -- but it means the poller thread itself can be blocked in a single `Touch.read_raw()` call for over a second, during which it also isn't servicing keyboard reads (both happen in the same `_poll_once()` pass).

## Why this is probably not the same root cause as #69

#69's root cause was the legacy `machine.I2C` `timeout=` kwarg only capping a single clock-stretch *event*, not the whole transaction -- explaining stalls up to the tens-of-ms range. A 1.35-**second** single stall is two orders of magnitude beyond that story and beyond anything a C3 clock-stretch scenario should produce (the keyboard's own worst case, uncapped, tops out around 60ms in earlier #69 sessions). Candidates, unverified:

- `Touch.read_raw()`'s `readfrom_mem`/`writeto_mem` (register reads at `REG_STATUS`/`REG_POINT0`, `addrsize=16`) may hit a different, worse-behaved code path in the legacy driver than plain `readfrom` -- worth checking whether the GIL-release patch (which wraps the shared `i2c_master_cmd_begin`) actually covers this call shape the same way.
- A GT911-specific condition (e.g. the touch controller stretching indefinitely on a bad/glitched sample, or entering some sleep/wake state) rather than a driver-timeout story at all.
- Possible interaction with the keyboard read landing mid-transaction on the shared bus (both peripherals share I2C(0) scl=8/sda=18) -- though the single-huge-stall-then-plateau shape argues against ordinary contention, which should recur, not happen once.

## Also observed, possibly related

The same serial capture ends mid-stream on a truncated, un-diagnosable exception:

```
MoybyteException in thread rx:
Traceback (most recent call last):
```

No further traceback lines were captured before the log cut off. Origin unclear (poller thread's own pass-level try/except should swallow ordinary read failures; this looks like it escaped from somewhere else, possibly WebView/WebSocket-related given "rx"). Flagging for correlation if it recurs -- not enough here to act on yet.

## Next steps

1. Instrument `Touch.read_raw()` similarly to `TDeckKeyboard._timed_read` (already has per-call stats via `Touch.stat_*`) but log the *first* multi-hundred-ms+ stall's context specifically (was it right after boot? after a keyboard raw-mode switch? cold vs warm touch controller?).
2. Try isolating touch onto its own single-transaction timeout probe (independent of the keyboard's `I2C_TIMEOUT_US`) to see if capping produces a `to=` count instead of a silent multi-second "success," mirroring the #69 diagnostic path.
3. If it reproduces reliably at boot, check whether it's a one-shot GT911 init/wake stall rather than a steady-state problem -- the "set once, never grows" shape looks more like a boot-time event than an ongoing per-touch tax.

Related: #69 (keyboard fix, closed -- same poller thread now carries this too).

## Comments (4)

### nikola-j — 2026-07-07

## Fingerprint VERDICT (owner flash, 2026-07-08): the giant stall is a BOOT-WAKE ONE-SHOT in the status read

The new per-phase instrumentation (42c8883) answered the issue's question on its first capture:

```
tfirst(t=4377ms status st=128 n=1)   touch max=2758.0ms
```

- **n=1**: it is the very FIRST touch read the poller ever makes.
- **t=4377ms**: ~4.4s after boot (the poller's first pass).
- **phase=status**: the stall lives in the `REG_STATUS` read itself — the GT911 clock-stretches the first transaction while it finishes its own boot/calibration.
- **st=128** (0x80): the read then SUCCEEDS with buffer-ready — not an error, just a ~2.7s stretch.

So the "set once, never grows" max is confirmed as a wake one-shot, exactly next-step 3's hypothesis. It is fully absorbed by the #69 poller thread (no frame impact); its only side effect is delaying the keyboard reads queued behind it on the first pass — harmless at boot. **No fix needed for the one-shot** (moving it into `Touch.__init__` would just add 2.7s to boot time).

**The remaining real problem is the CHRONIC stall rate**: this session `touch >20ms = 638/3824 reads (17%)`, kbd `max=982ms` (queued behind touch on shared passes). Taps land late enough to feel like stutter in touch games. Next step remains the INT-pin approach: gate I2C reads on the GT911 INT line (T-Deck exposes it) so the poller only transacts when the controller has data — cutting stall exposure ~50x and making tap latency deterministic — with a slow periodic safety poll as the fallback if INT turns out miswired/mispolarized. Needs the pin confirmed on hardware before wiring.

### nikola-j — 2026-07-07

Second fingerprint class from the 2026-07-08 session (third flash): **no boot-wake stall that boot** (touch max stayed 72.8ms for the first 150s), then ONE **493ms stall in the status phase with st=0** at read n=4056 (`tfirst(t=151089ms status st=0 n=4056)`). So the catastrophic stalls come in two classes — the boot-wake one-shot (~1.5–2.8s, not every boot) and rare steady-state status-phase stalls — both fully absorbed by the #69 poller. The chronic 15–20% of reads >20ms remains the real target; the INT-pin gating approach stands as the next step (only transact when the GT911 raises INT; slow safety poll as fallback). Needs the INT pin confirmed on hardware.

### nikola-j — 2026-07-13

## INT-pin gating SHIPPED (bf4d595) + on-glass verdict (2026-07-13): the gate works — and overturns the chronic-stall model

### What shipped

`Touch.should_read()` gates the GT911 transaction per poller pass (`moybyte.input.InputPoller._poll_once` consults it): read on an **INT edge** (GPIO16, both-edge IRQ so polarity never matters), **while a finger is down** (full-rate tracking — the release report is never missed), or on a **250ms safety heartbeat**. The gate **self-engages only after the first observed edge** (`_int_seen`), so a miswired/mispolarized pin degrades to today's every-pass polling, never dead touch — which is why it could ship before the pin was hardware-confirmed. `INT_GATE = False` is the one-line A/B revert. I2CSTAT grew `int=` (cumulative edges) and `skip=` (gated passes) so the verdict reads straight off the serial line.

### On-glass results (owner flash, Tap Only Red ~110s, PERF DIAG ON / SD LOG OFF)

**Confirmed:**
- **GPIO16 is the INT pin, live**: `int=` climbed 464 → 6457 across the play session, only while touching (frozen 5763 → 5763 during a no-touch stretch). Gate engaged: `skip=3007` by session end.
- **Idle traffic collapsed ~10x**: no-finger touch reads dropped from every-pass to ~4–6/s (heartbeat + edges).
- **Boot one-shot as fingerprinted**: `max=2191.7ms`, `tfirst(t=3078ms clear st=128 n=1)` — first-ever read, absorbed by the poller.
- **Zero regression**: 48–56fps play, taps and releases all landed.

**Overturned — the "chronic 15–20%" model was dilution:**
- Reads made **while a finger is down stall >20ms ~75–90%** of the time (e.g. one 3s interval: 33 reads, 29 stalled, `int` Δ+497).
- **Idle heartbeat reads stall ~27%** (11 reads, 3 stalled, `int` Δ0).
- Whole play session: 468/704 reads >20ms (66%).

The old 17% average hid this shape behind hundreds of cheap empty polls per second: the GT911 clock-stretches almost every read made **while it's actively scanning a touch**. Those reads are exactly the ones the gate must allow (they carry the coordinates + the release), so **the gate cannot shorten a tap's own read — expected tap latency is unchanged** (~one 20–45ms stretched read ≈ 1–2 frames). Its real win is idle bus hygiene + the poller thread stalling far less when nobody is touching.

### Where the "taps feel late" symptom stands

Two remaining latency sources, both visible in the same log:
1. The tap's own stretched read (~20–45ms, intrinsic to the GT911 mid-scan stretch; likely not fixable from our side).
2. **The keyboard read runs FIRST in every poller pass**, and raw-mode kbd reads during play stall hard (kbd `>20` went 1 → 436, max 112ms) — a tap whose INT edge lands during one waits behind it. If taps still *feel* late, the cheap next lever is pass-reordering: when an INT edge is pending, take the touch read before (or instead of) that pass's kbd read.

**Acceptance test = feel.** If touch games feel fine now, this issue can close on this verdict; if not, the kbd-first reorder is the next targeted change.

### nikola-j — 2026-07-13

Owner feel verdict on the flashed build: touch plays fine — taps land well. Closing on the INT-gate ship (bf4d595) + the on-glass verdict above; if tap latency ever resurfaces, the recorded next lever is the kbd-first pass reorder (touch read jumps the queue when an INT edge is pending).
