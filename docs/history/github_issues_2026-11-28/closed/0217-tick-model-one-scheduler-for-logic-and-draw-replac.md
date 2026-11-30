# #217 — Tick model: one scheduler for logic and draw, replacing FRAMESKIP and the p8 shim's accumulator

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:carts
- **Author:** nikola-j
- **Created:** 2026-09-01
- **Updated:** 2026-09-18
- **Closed:** 2026-09-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/217

## Description

## One line

Replace FRAMESKIP, `FPS_GOVERNOR` and the p8 shim's private accumulator with **one
scheduler in the Player**: logic at the cart's declared rate, draw on an integer
divisor chosen adaptively, exposed as a single STEADY / FREE setting.

## The problem: one contract, four implementations

SPEC.md §5 already describes a console tick model, and it is PICO-8's:

> The console ticks at 30 Hz. A cart may declare `"fps": 60` … `_update(dt)` and
> `_draw()` are each called once per tick, in that order. A host under load MAY skip
> `_draw()` on alternating ticks while continuing to call `_update(dt)` at the full
> rate — this is the only sanctioned form of degradation.

Four places implement pieces of it, none of them all of it:

| where | does | does not know |
|---|---|---|
| the loop | uncapped 60; `Player.tick(dt)` hands the cart **raw loop dt** | there is no fixed tick at all |
| FRAMESKIP | drops every second draw — §5's degradation, as a manual toggle | it also forces `frame_cap_fps` to 30, *because p8 carts self-pace* |
| p8 shim | reimplements the whole model in-cart: accumulator, catch-up cap, `ticked` gate, btnp latch spanning console frames | its own comment says why: *"the shim cannot verify the host is doing it"* |
| netplay lockstep (#65) | renders on the shared 30 Hz tick | explicitly refuses to stack with frameskip |

The couplings are already recorded as scars. `frame_cap_fps` notes that an uncapped
skip loop made p8 carts **slower** (20 → 16.5 Hz) because two accumulators fought;
#65 refuses to compose with frameskip for the same reason.

And a bug fell straight out of the gap: the p8 importer declared `"fps": 30` for
every cart including `_update60` ones, `frame_cap_fps` reads that field, so a 60 fps
cart got a 30 Hz loop while the shim ran 60 Hz logic — two cart ticks inside one
console frame, which is exactly the doubled-btnp-edge bug fixed in 2026-09-01's
porter work. (Fix ready, see "Phase 0".)

## The model

**Logic runs at the cart's declared rate, always.** 30 default, 60 opt-in. It is
never reduced: reducing it *is* slowdown, which §5 forbids. Frame-counted carts —
every imported PICO-8 cart, and plenty of kid carts that just do `x += 1` — play at
the wrong speed the moment the logic rate moves.

**Draw runs at rate ÷ N**, N an integer, chosen adaptively.

*Why an integer divisor and not "just run at 45":* to draw 45 times from a 60 Hz
tick you draw on 3 of every 4 ticks — intervals of 16.7, 16.7, 33.3 ms. That uneven
1-1-2 delivery judders; 30-from-60 is perfectly even. The on-glass note in
`frame_cap_fps` ("38-55 and jittery" → "30 and rock solid") was measuring
*irregularity*, not the number. 45 is only reachable evenly from a 90 Hz tick.

Draws must also land on ticks because a cart's `_draw` reads live state and
rasterises immediately — there is no retained scene to interpolate between, which is
the one piece of the modern fixed-timestep pattern we cannot have.

**STEADY / FREE is one parameter: the re-evaluation period.**

| | period | behaviour |
|---|---|---|
| STEADY (default) | ~2-3 s, rolling window + hysteresis | holds a cadence, but follows a scene change |
| FREE | ~every frame | follows load instantly, judders at transitions |

One scheduler; STEADY is FREE with a longer memory. Re-evaluating on an interval
matters: a heavy main menu must not condemn the game, and a boss fight gets its own
verdict a couple of seconds in.

STEADY also adapts **per board** — the same cart settles at N=1 on the P4 and N=2 on
the Guition, each steady at its own best rate, instead of a global cap that
penalises the fast board.

**When even the logic cannot hold**, nothing preserves game speed for a
frame-counted cart. The scheduler runs as fast as it can and REPORTS the miss. It
does not quietly halve the logic rate to look steady — that is silent slowdown.

## What gets deleted

- `FRAMESKIP` setting — becomes "N ≥ 2", chosen by the host
- `FPS_GOVERNOR` — STEADY is the governor, done properly
- `frame_cap_fps`'s p8 special case — exists only because carts self-pace
- the p8 shim's `P8_DT`, accumulator, catch-up cap and `ticked` gate
- the shim's cross-console-frame btnp latch — with one update per tick guaranteed,
  the doubled edge becomes structurally impossible rather than patched

No loop sleep: owner call 2026-09-01 — these ESP32s draw almost the same power idle
as loaded, so capping the loop buys nothing and the loop can free-run while the
scheduler decides ticks.

## Do this first: measure the split

Every decision the scheduler makes depends on **cost per logic tick vs cost per
draw, per board**, and we do not have that number for real carts. #66's Bench twins
already isolate the phases (IDLE / LOGIC / DRAW) — that is the instrument.

Worth stating as a hypothesis to test rather than assume: #66's current per-cart fps
do **not** translate to this model. Today the loop runs logic *and* draw every loop
frame, so a cart reading 49 fps is running its logic 49×/s when 30 would do. Most
carts should therefore be asked to do **less** work than they do now and hold their
declared rate with headroom. Measure before believing it.

## The ledger's meaning changes (#66)

"fps" stops being *how fast can we go* and becomes *did this cart hold its tick on
this board, and with how much headroom*. Under a locked model most rows read 30,
which will look like a regression and is not one — it is the intended console
behaviour. #66's body needs rewriting to match, and #77's levers stop chasing "more
fps" and start buying "hold the tick with room to spare".

## Phases

- **Phase 0** — importer declares the cart's real rate (`fps: 60` for `_update60`).
  Standalone bug fix, ready, independently valuable.
- **Phase 1** — measure logic/draw split per board via the Bench twins.
- **Phase 2** — scheduler in `Player.tick`: declared-rate logic with catch-up, draw
  on divisor N. Land with Phase 3.
- **Phase 3** — shrink the p8 shim to a passthrough; move the btnp latch to per-tick.
- **Phase 4** — STEADY / FREE setting; delete FRAMESKIP and `FPS_GOVERNOR`.
- **Phase 5** — rewrite #66's body around "tick held / headroom".

## Risk and nets

Pacing touches pixel goldens and every number in #66. Nets: both p8 cart gates
(moy-spec `make -C libmoy p8-carts`, moybyte `tests/test_p8_corpus.py`), the shell
goldens, `tests/test_frameskip.py` (which this obsoletes and should replace), and
on-glass runs on all three boards.

Do **not** fold netplay lockstep (#65) into the same change — it should compose with
the new model, but as its own step with its own measurement.

## Open

- SPEC §5 says "hosts that cannot sustain 60 fall back to 30". Under this model the
  fallback belongs in the **draw divisor**, not the tick — the logic rate should
  never drop. §5's sentence probably needs correcting.
- §5 also says "the console ticks at 30 Hz" while the product ships uncapped 60
  (affirmed twice in `console.py`'s FPS_GOVERNOR block). This change closes the
  divergence by making the cart's rate independent of the loop's; the spec text
  should then say so.

## Comments (6)

### nikola-j — 2026-09-01

## Phase 1 measured: the logic/draw split, on glass, for real imported carts

Measured 2026-09-01 with `tools/p4_perf.py`, median of ~6 samples per cart.
Two boards; **the T-Deck was not attached, so it is absent, not 0.**

Carts: three imported PICO-8 carts chosen for weight, plus two native carts as
controls — if a control moves, the finding is not about the shim.

### Shipping fps (diag OFF — the honest number)

| cart | declares | P4 | Guition S3 |
|---|---|---|---|
| bunnysurvivor 9 | 60 | 51 | 25 |
| celeste2 | 30 | **63** | **39** |
| moss moss | 30 | 22.5 | 9 |
| Hop Quest *(native control)* | — | 51 | 44 |
| Sky Run *(native control)* | — | 57 | 49 |

### Frame budget (diag ON) — draw / logic / render / chrome, ms

`draw` is the whole draw phase; `render` (cart draw) and `chrome` sit inside it.
Diag is itself a frame eater (#68), so these rows run slower than the table above.

| cart | P4 | Guition S3 |
|---|---|---|
| bunnysurvivor 9 | 17 / 2 / 6 / **8** | 33 / 6 / 11 / **15** |
| celeste2 | 9 / 0 / 1 / **7** | 21 / 1 / 5 / **16** |
| moss moss | 43 / **32** / 0 / 10 | 107 / **92** / 0 / 15 |

## What this settles for the scheduler

**1. The hypothesis in "Do this first" is CONFIRMED, and it was the right thing
to doubt.** celeste2 declares 30 and runs at 63 (P4) / 39 (Guition) — it is
running its logic at more than double its declared rate, burning the surplus for
nothing, because the loop calls update every loop frame. Under the proposed model
it holds 30 with real headroom on both boards. This is the cart that shows why
most #66 rows dropping to 30 is the intended behaviour and not a regression.

**2. A draw divisor is the right lever for two of three carts, and useless for
the third.** bunnysurvivor on the P4 costs 2 ms of logic against 17 ms of draw —
an 8:1 split, so N=2 buys nearly the whole frame back and 60 Hz logic is
comfortable. moss moss is the opposite: **92 of its 107 ms is logic** on the
Guition. No draw divisor saves it. This is exactly the "when even the logic
cannot hold" case — it must report the miss, and the value of that clause is now
measured rather than assumed.

**3. `chrome` is a fixed, cart-independent tax and on the Guition it is the
single largest term.** 7–10 ms on the P4 and 15–16 ms on the Guition *regardless
of what the cart does*. celeste2's own drawing is 5 ms on the Guition; the chrome
around it costs 16. That is roughly half a 30 Hz budget and most of a 60 Hz one,
spent before any cart runs. It is not a scheduler problem and does not belong to
this issue, but it caps everything this issue can deliver on the S3, so the
scheduler should be measured against it rather than credited with it.

**4. The shim is not the bottleneck — on the P4.** bunnysurvivor imports at 51
against native Hop Quest's 51. On the Guition the same cart reads 25 against Hop
Quest's 44, so the shim's overhead scales worse on the S3 than the native path.
Phase 3 (shrinking the shim to a passthrough) should therefore be measured on the
Guition, where it has something to win; the P4 will show ~nothing and that would
wrongly read as "no gain".

**5. Phase 0 is live in these numbers.** bunnysurvivor's manifest now declares
`fps: 60` and the board honours it.

### Caveat on one row

moss moss reports `render=0` on both boards while its logic dominates, so its
drawing is being attributed to the logic phase. The likely cause is that it draws
inside coroutines resumed from update — **not verified**. Its logic/draw split is
therefore the one number here that should not be trusted as a split; its total is
fine.

### Reproduce

```
tools/p4_perf.py --board p4          --secs 12 "bunnysurvivor 9" "celeste2" "moss moss" "Hop Quest" "Sky Run"
tools/p4_perf.py --board guition_s3  --secs 14 --diag "bunnysurvivor 9" "celeste2" "moss moss"
```

### nikola-j — 2026-09-01

## The T-Deck, and a CORRECTION to the comment above

All four boards are now on the same firmware, so the Phase 1 table is complete.
It also breaks a claim I made in the previous comment, which was measured badly.

### Correction: `chrome` is NOT cart-independent, and I only thought so because I never measured a native cart

The comment above says chrome is "a fixed, cart-independent tax … regardless of
what the cart does". That was drawn from three imported carts and **no native
control with `--diag` on**, so "independent of the cart" was never actually
tested — every row I had was the same kind of cart. With native controls
measured on all three boards:

| board | native cart | imported p8 cart |
|---|---|---|
| P4 | 8 ms | 7–8 ms |
| Guition S3 | 8 ms | **15–16 ms** |
| T-Deck | 3 ms | **12–13 ms** |

So the claim is true on the P4 and false on both S3 boards, where an imported
cart costs 2–4× the chrome a native one does. That is a per-board verdict that
did not transfer, which is exactly the failure mode CLAUDE.md warns about — and
I generalised from the one board where it happened to hold.

**Hypothesis, NOT verified:** the p8 carts present a 128×128 surface that has to
be upscaled into the panel, and the P4 has `blit565_scale` — the one-call
integer-upscale composite its README describes — while the S3 boards do not.
If that is the cause, giving them the same path is worth ~8 ms/frame on every
imported cart, which is a larger lever than anything the scheduler can offer
those two boards. Someone should confirm the mechanism before anyone builds it.

### Shipping fps (diag OFF), all four boards

| cart | declares | P4 | Guition S3 | T-Deck |
|---|---|---|---|---|
| bunnysurvivor 9 | 60 | 51 | 25 | 31 |
| celeste2 | 30 | **63** | 39 | 52 |
| moss moss | 30 | 22.5 | 9 | 9 |
| Hop Quest *(native)* | — | 51 | 44 | **59** |
| Sky Run *(native)* | — | 57 | 49 | **59** |

**The T-Deck inverts the ranking.** It is the FASTEST board on native carts (59,
which is the governor's ceiling, not the board's) and slower than the P4 on every
imported one. So "which board is quickest" has no answer independent of what it
is running, and #66's ordering should not be read as a property of the hardware.

### Frame budget (diag ON) — draw / flush / logic / render / chrome, ms

| cart | P4 | Guition S3 | T-Deck |
|---|---|---|---|
| Hop Quest *(native)* | 15/0/1/6/8 | 16/0/1/7/8 | 12/0/1/8/3 |
| Sky Run *(native)* | 15/0/0/6/8 | 16/0/0/7/8 | — |
| bunnysurvivor 9 | 17/0/2/6/8 | 33/0/6/11/15 | 29/0/5/12/12 |
| celeste2 | 9/0/0/1/7 | 21/0/1/5/16 | 18/0/0/4/13 |
| moss moss | 43/0/32/0/10 | 107/0/92/0/15 | 104/0/93/0/10 |

### What still stands from the previous comment

- **celeste2 declares 30 and runs at 63/39/52** — it burns 1.7–2× the logic it
  needs on every board. The scheduler's central claim is confirmed three times.
- **moss moss is logic-bound everywhere** (92–93 ms of ~105 on both S3 boards).
  No draw divisor helps it; it is the "report the miss" case, and it now has
  three boards' worth of evidence rather than one.
- **bunnysurvivor's 8:1 draw:logic split on the P4** makes N=2 obviously right
  there. On the T-Deck it is 29:5, so the same lever pays there too.
- The `render=0` caveat on moss moss holds on all three boards, so whatever
  misattributes its drawing into logic is not board-specific.

### Reproduce

```
tools/p4_perf.py --board tdeck --secs 12 "bunnysurvivor 9" "celeste2" "moss moss" "Hop Quest" "Sky Run"
tools/p4_perf.py --board tdeck --secs 14 --diag "bunnysurvivor 9" "celeste2" "moss moss" "Hop Quest"
```

Carts reach a board with `tools/push_cart_wifi.py --board <b> --dir <cart>.moy
--dest <carts_root>/<cart>.moy`, then `ws.rescan_carts()` — no reboot.

### nikola-j — 2026-09-02

## 2026-09-02 — what the p8 shim's accumulator does now, for whoever builds the one scheduler

The shim's pacing was rewritten twice today and the rule that survived is PICO-8's own: a late frame runs extra ticks to catch up **only while a tick costs under half the cart's period** (measured per tick on the host clock); past that line a late frame slows time. The old four-tick catch-up snowballed (a tick that barely overran cost two the next frame, then three: moss moss and dank tomb sat at 8 fps on the S3 boards). A first attempt that never caught up broke the pinned property that a 60 fps cart on a 30 fps host runs two ticks a frame. Debt past one period is written off. moy-spec `2cd889a`.

Two facts a unified scheduler must keep: `_draw` never runs before the first `_update` (the shim's guard started `ticked = true`, so a board whose first console frame came in under one cart period drew before any update — dank tomb's player light was positioned by its first update and its first draw indexed nil, randomly, on every board; moy-spec `84f0d57`, `run_cart --dt` reproduces it); and a 60 fps cart's two-ticks-per-draw is PICO-8's own degraded mode, not ours to improve on.

### nikola-j — 2026-09-10

## 2026-09-10 — a 60fps imported cart ran its logic at 27Hz, and the divisor that should have fixed it was pinned (dev `8828257`)

The tick model's whole premise is that logic is never reduced, because reducing it IS slowdown for a frame-counted cart. On every board, every imported `_update60` PICO-8 cart was getting exactly that slowdown, and the mechanism was an input, not the arithmetic.

`Player._run_ticks` times `upd(dt)` and hands it to `sched.note_tick()`. For a Python cart `_update` IS the logic. For a LUA cart moycore runs `_update` and `_draw` back to back inside that one call, so what the scheduler received was the whole frame. `tick_cost` feeds two rules that both read it as the logic alone — the catch-up test for a CHEAP tick, and the pin that says no divisor can help a tick already costing a period. Measured on a T-Deck, `dank tomb` at 60Hz fused to **25.7 ms against a 16.7 ms period**, so the pin fired every window and held N at 1 — while the scheduler's own `fits(3)` was True. And because N stayed 1, no tick-only frame ever ran, so `_t_known` stayed False and the model could never learn that its non-drawing frame is cheap. A bootstrap that could not start.

The runtime already answers this for the DRAWBRK split, and for the same reason (`frame_split()` hands back the halves in ms because the loop's clock cannot see them). The scheduler asks it too now; a runtime with no split — a Python cart, or a moycore older than `tick_split` — keeps the measured frame, which is right there.

### On glass, both changes in (this fix + the C verbs of `7e842ba`)

| board | before | after |
|---|---|---|
| Guition P4 | `tick=60/1 miss=55`, 27 fps drawn | `tick=60/2 miss=1`, **29 fps drawn** |
| T-Deck | `tick=60/1 miss=55`, 27 fps drawn | `tick=60/3 miss=0`, 20 fps drawn |
| Guition S3 | — | `tick=60/3 miss=0`, 20 fps drawn |
| T-Deck, low mem sky | — | `tick=60/1 miss=0`, 21–24 fps drawn (catch-up carries it) |

`tick_cost` reads 1.5 ms where it read 25.7. **On the P4 this is a strict win** — correct game speed AND a higher drawn rate. On the two S3 boards it is the trade the model was designed to make and could not: full speed at 20 drawn frames, instead of half speed at 27. That is now a real choice rather than a broken one, and if the drawn rate is judged too low for a kid, the knob to argue about is `MAX_DIV` or the manifest rate, not the pin.

**A metric warning for the next pass, learned twice today.** `fps` is a DRAWN rate the divisor derives, so it cannot show a logic-tick recovery — a previous pass declined two verbs against it. And `miss` is a FRAME count, not a tick count: it measures frames whose tick debt was written off, so it tracks the frame rate and rises as the frame gets faster (`miss/fps = 2.00–2.03` across 16 sampled rows). Neither is the dial. Measure frames and milliseconds off the board's own clock, and read `tick=rate/div` for whether the logic held.

### nikola-j — 2026-09-10

## The pin asked the wrong question, and its answer froze

`dbcc5cc`. A divisor buys **fewer drawing frames**. So it keeps paying while a
tick-only frame is cheaper than a drawing one, and stops when it is not — the
question is `T >= D`, not `T >= P`.

dank tomb on the T-Deck, measured on glass: D=42 ms, T=17.9, logic 2.5 ms,
period 16.7. **No divisor fits, and that was never the question:**

| N | cycle | ms/tick | ticks/s |
|---:|---:|---:|---:|
| 1 | 42.0 ms | 42.0 | **23.8** |
| 3 | 77.8 ms | 25.9 | **38.6** |
| 4 | 95.7 ms | 23.9 | 41.8 |

`T >= P` read `17.9 >= 16.7`, pinned N at the **worst of the four**, and
returned — skipping the step-up and the probe. And at N=1 every frame draws,
so nothing re-prices T: **the pin froze the evidence that caused it.** Watched
live on the board, `tick_frame` sat at `0.01795` to five decimal places for
thirty-five seconds while `draw_frame` moved every sample. Two runs of the
same cart on the same board landed on different divisors depending only on
what T happened to hold when the first window closed.

**On glass, logic ticks a second against a declared 60:**

| board | before | after | drawn | div |
|---|---:|---:|---:|---:|
| T-Deck | 23 | **59.3** | 23 → 19.8 | 1 → 3 |
| Guition S3 | — | **58.8** | 20.2 | 3 |

Moss moss — the cart this pin was written for — still pins, now for the stated
reason: its tick-only frame (49 ms) costs *more* than its drawing frame (37),
so drawing less often makes it slower (27.0 ticks/s at N=1 against 23.3 at
N=2). Measured 19.0/30 on the T-Deck, unchanged. Petal quest holds 30/30 at
N=1. Crimson night steps to 2 and gets its full 30 Hz logic, which the same
pin was holding back.

The change can only **unblock** a step-up — `fits()` and two late windows still
gate every one — so no cart can reach an N it could not reach before.

### One thing left open, deliberately

At N=3 dank tomb delivers **59.3** ticks where `D + (N-1)*T` predicts 38.6.
The flush is async: a drawing frame kicks the DMA and the *next* frame pays
the tail — one tail per **cycle**, which `D + (N-1)*T` multiplies by every
tick-only frame. The estimate is pessimistic by about a tail. I left it: it
errs toward drawing more often, which is the safe direction, and correcting it
means measuring the marginal frame cost rather than a frame's wall time. That
is the next thing here if this issue is reopened.

### nikola-j — 2026-09-18

Shipped on `dev` (`26dc271`, then `dbcc5cc`). One scheduler in the Player (`runtime/tick_model.py`) runs a GAME's logic at its manifest rate — 30, or 60 by `"fps": 60` — never reduced, and draws on an integer divisor picked from what draw frames actually cost. FRAMESKIP and `FPS_GOVERNOR` are both deleted. Settings → STEADY (persisted, serial `steady 0|1`) is the one knob: how long the divisor remembers before it re-decides. The loop does not sleep while a game is paced; `frame_slot_ms` reports the cart's tick, and PERF's `tick=rate/div miss=n` is how a cart says whether it held it.

`dbcc5cc` fixed the pin that was the original finding: it asked whether a tick-only frame beat the PERIOD when the question is whether it beats a DRAWING frame. Dank tomb was running its logic at 23Hz of a declared 60 for want of that. It can only unblock a step-up — `fits()` and two late windows still gate every one — so no cart reaches an N it could not reach before. On glass after: crimson night steps to 2 and gets its full 30Hz logic; petal quest holds 30/30 at N=1; the T-Deck's 19.0/30 is unchanged.

Guards: `tests/test_tick_model.py`, plus `tests/test_device_boot.py`, `tests/test_device_diag.py`, `tests/test_seed_carts.py`, `tests/test_tools_smoke.py`.

Left open deliberately, and it is the thing to pick up if this is reopened: at N=3 dank tomb delivers 59.3 ticks where `D + (N-1)*T` predicts 38.6. The flush is async, so a drawing frame kicks the DMA and the NEXT frame pays the tail — one tail per cycle, which the estimate multiplies by every tick-only frame. It errs toward drawing more often, which is the safe direction; correcting it means measuring the marginal frame cost rather than a frame's wall time.
