---
name: perf
description: Measure a Moybyte cart's frame rate or frame cost on a board, pick the meter that answers the question (PERF, VERBS, LUAPROF, PERFCNT, moy_prof), and record the result where numbers live (the generated ledger in docs/perf/). Use before measuring, optimizing, or proposing a performance lever -- it points at the levers already settled (docs/perf/levers.md).
---

# Performance

The numbers are generated ledgers in `docs/perf/` (owner, 2026-11-15):
`docs/perf/ledger.md` is each board's per-cart fps and frame ms and its desk,
written by `tools/perf_ledger.py` from the perf records of one protocol, which
it names, and never edited by hand. The decisions are `docs/perf/levers.md`: the frame budget
model, the shipped levers, the tried-and-reverted list and the open ones —
read it before proposing a lever. The story behind a number (a bisect, an A/B,
a deep dive) is a comment on its issue: **#66** for the carts, **#58** for the
P4, **#67** the Lua tier, **#158** the compiled tier.
`docs/perf_native_gap_v1.md` (**#77**) is the cross-board strategy. Never
paste a measured number into a doc.

## Measure

```bash
tools/board.py tdeck perf "Brick Siege"              # median drawn fps over 8 s, cart ended after
tools/board.py tdeck perf "Brick Siege" --diag       # + draw/flush/logic/render/chrome ms
tools/board.py guition_s3 perf "Jet Teapot" --uncap  # every loop frame draws: the compiled carts' floors
python3 tools/p4_perf.py --board p4                  # the roster, one row a cart
python3 tools/p4_cart_bench.py --board tdeck         # the two Bench carts' phases
python3 tools/shell_bench.py --board p4 --out DIR --gate     # one board's shell run: apps, Editor, pause, memory, p4_bench's runs, the roster
python3 tools/shell_bench.py --board p4 --out DIR --report --against OLD   # its tables beside an earlier run's, regressions flagged
python3 tools/input_bench.py --board p4 --out DIR --only Code      # scrolling and text surfaces, presented-frame p90 per input
python3 tools/input_gate.py gate --board tdeck,p4 --dev WT --cand WT --out DIR   # a surface's move gate: the boards at once, fresh-flash candidate runs against dev's newest stored runs (--fresh-dev benches dev beside it), p90 verdicts; a stale image is built first
python3 tools/input_gate.py iter --board tdeck --cand WT --rows "Code:fling"      # one run of a few rows against the stored dev baseline
tools/board.py perf-baseline tdeck --image COMMIT    # the pass's perf phases by hand on a just-booted board (`fresh`), beside its last fresh run
python3 tools/perf_accept.py tdeck "Brick Siege fps" --why "#66: ..."   # an intended move: the metric's gate baseline restarts after it
```

Every `tools/board.py pass` measures inside each board's suite
(`tests/glass/perf.py`, `tests/glass/test_perf.py`; the phases are
`tools/perf_pass.py`'s): the boot animation of the boot the pass gave the
board first (its fps, dropped frame slots, longest gap and longest and mean
draw, from the kernel's `boot_play`; a second reading is a reboot of its
own), a start probe next (the desk
idle, the heaps, internal SRAM by part, Star Catcher), the rest of the roster
late in the suite (a window drag where there are windows, the carts' drawn
fps and frame ms, Jet Teapot uncapped, and the PICO-8 bench where the board
runs Lua: `tools/p8_bench.py`'s BBS carts from this machine's corpus, each
scripted into play and measured uncapped, ABSENT where the corpus lacks
one), the memory cycle (`test_perf_memory_cycle`: one cart per runtime
opened and closed, every memory read after each, and what a run leaves
behind past `tools/perf_drift.py`'s CYCLE floors fails the pass; a Zero's
suite cycles its Lua service and, on the C3, a module in place), the starts
under a grown Lua heap
(`tests/glass/test_sram.py`) and, last, the drift checks that hold the
suite's end to its start. A roster cart a removal record took off the board
(an optional built-in, `moy_seed.note_removed`) is put back first, and the
check says so (`CartManager.put_back`). The suite writes one record of the
`pass` protocol; `--record` (the landing pass's) appends it to the
machine's history (`~/.cache/moybyte-perf/<board>.jsonl`), and a pass
without it only reads that history.

Two UI tree probes run outside the pass: `tools/idle_paint.py` soaks a
board to find a page that keeps painting with nothing changed, and
`tools/long_rows.py` measures a long list while rows arrive (#352).

**Perf is a gate** (owner, 2026-11-27). Each metric is held to the median of
the board's last ten `pass` runs at other commits, within a band of the
largest of its unit's floor, four relative MADs of those runs and three of
its own samples (`perf_pass.verdict`); internal SRAM has a band of its own, a
few KiB, because its numbers repeat to within half a KiB. A reading past the
band is taken once more in the same run, and the check fails only when both
are past it; a LOST metric (it measured nothing) fails too, and a failed
metric never becomes a baseline (docs/testing_2026-12.md section 5). A
board with fewer than five `pass` runs warms: it records and gates
nothing. A change meant to move a number is accepted with
`tools/perf_accept.py BOARD METRIC --why "#N"`, never by widening a band. The
block under the pass's table sets each metric beside that baseline and names
the internal SRAM parts that moved since the board's run before. Records of
the separate stage the pass ran until 2026-12-01 (`after-suite`) and
`perf-baseline`'s (`fresh`) compare with nothing new. The pass then prints the
`tools/perf_ledger.py` command that rewrites `docs/perf/ledger.md` from those
records; commit the ledger when a pass is worth publishing (`--baseline COMMIT`
sets each board beside a chosen run). What the block flags is measured again
with the tool for the question, and that story goes to the issue as a
comment.

`perf` drops the first 4 s (caches, cold flash), takes only samples naming the
cart it started, medians the drawn fps (a GC spike lands in one sample), ends
the cart and puts diag and uncap back. It prints the conditions; keep them
equal across an A/B:

- **PERF DIAG** is off by default (kid mode, #68) and its meters are frame
  eaters, so `perf` and `p4_perf.py` measure the SHIPPING fps with it off.
  With it off a board writes no periodic line at all -- no PERF, no diag tick,
  no AUDIORATE, no SD trace (owner call 2026-09-30: every line is garbage the
  collector stops the frame for) -- so that fps is read off the drawn-frame
  counter (`pump.drawn`, the kernel loop's, the one PERF's `fps=` is taken
  from: the console's frames and a kernel run's in front) across 2 s
  windows. `--diag` turns the diag on and reads the PERF lines for the phase
  ms; the on-glass helpers (`tests/on_glass.py`'s `perf_diag`) arm it too,
  because the suites' floors were set with it on. Say which. DIAG SD LOG stays
  off for serial measurement (it stutters).
- **The FPS chip off.** SHOW FPS is off by default, and the `diag` word
  switches the chip with the diag, so `perf`, `p4_perf.py` and the pass's
  perf phases (`p4_perf.set_diag`) measure with the chip off whether the
  diag is on or not, a P4's suite (which runs under the diag) included, and
  put back the chip they found. What the chip itself costs a frame is #250.
- **WiFi off** — the radio is a lease; `wifi_held` in `state` names holders.
- **LINKED** means a second console in the same two-player cart made it a real
  ESP-NOW match on the shared tick (#65): move the peer and re-measure.
- **The tick model (#217)** runs a game's logic at its manifest rate and draws
  on a divisor; PERF's `tick=rate/div miss=n` says whether it held its tick.
  `uncap 1` makes every loop frame draw; Settings → STEADY (`steady 0|1`) is how
  long the divisor remembers.

Measure the one claim the change is about, before and after, on the boards it
touches — not a ritual baseline. A branch of several speedups is measured before
against all of them together, one run each per deciding cart, and a second only
where the difference is under about 5 %; a step alone only when that result looks
odd or the step might cost something: a board runs one thing at a time. Account for the WHOLE frame before choosing a
lever: partial instrumentation has produced confident wrong answers. Stop when
the best remaining lever is a few hundred µs a frame.

## Which meter

| question | meter |
|---|---|
| fps and the frame split | `PERF` (`runtime/system/perf_line.py`, every board, ~2 s, under PERF DIAG) |
| a match's lost ticks | `PERF`'s `lock=late/stall/slew/delay/margin` beside `net=`: ms per second of tick schedule lost to this console's long frames, to waits on the peer and to the guest's phase, then the delay and the arrival margin (`docs/netplay_v1.md` §3) |
| the collector's stops | `PERF`'s `gc=n/us/max`: collections this sample, their pause and the longest, in µs (`gc.pauses()`, `tools/patch_gc_meters.py`; `-` where a build lacks it) |
| what each heap holds | `heapcaps`: PSRAM, internal and internal-DMA total/free/largest/low-water, and the gc heap's held/live/areas (`heapcaps_line` in `runtime/boot/dev_channel.py`) |
| WHO holds it | `tools/mem_census.py BOARD fresh\|after\|offheap\|cut\|...`: the boot trace (which step grew each gc area, and for what request), the `moy_alloc` registry by owner, each area's occupancy, live bytes by boot step (`arm live`), a compiled cart's PSRAM at the Player's fit check (`device/mem_census.py`'s header) |
| the S3 panel pump, draw batches, loop hitches | `HITCH` (a frame's work past 80 ms, by stage) and `LOOP` (the PERF period's average frame by stage, and its longest frame, `max`) are the kernel's on every console under PERF DIAG (`native/moy_kernel/moy_loop.c`); `device_diag`'s `DRAWBRK`/`BATCH`/`DRAW2`/`PUMP`/`I2CSTAT`/`WEBHOST` are staged on the T-Deck alone (each board.toml says why); elsewhere `state`'s `pump`/`fold`/`ppa`/`stages` read the same C meters |
| instructions or memory? | `PERFCNT`: `perfcnt on [event]`, then `perfcnt` — retired instructions per cycle over update and draw (`runtime/boot/dev_channel.py`; the strategy doc argues its readings) |
| code or data? which cache misses | `CACHECNT`: `cachecnt on` with a cart in front, then `cachecnt` — the cache controller's own counters (`moy_prof.cache`) per drawn frame: the instruction bus against the data bus (an S3 counts a data miss to flash and one to PSRAM as one), a P4's L1 and L2 with the L2's fills. The S3s and P4s; PERFCNT cannot see this cache, which sits outside the core |
| a Lua/p8 cart's draw | `VERBS`: `verbs on`, then `verbs` — per-frame calls and ms per verb. The canvas meters read zero on a Lua cart: it draws through libmoy's C verbs (`native/moycore/README.md`) |
| a Lua cart's own code vs the p8 shim | `LUAPROF`: `luaprof on`, then `luaprof` — samples on a VM instruction count, because a call hook would inflate the shim's small functions; it perturbs the frame and cannot see the collector (`luagc` for that) |
| the whole image, across tiers | `moy_prof`: `python3 tools/prof_sample.py --board tdeck --cart "..."` (`--frame 1` for the caller). PC-sampled from a GPTimer ISR, free at its default 1000 Hz, symbolized on the host; the module header says how each arch takes the PC. The only meter that sees the collector and costs living between tiers. `--pages` tallies the samples by memory: internal RAM, ROM, and each 64 KB page of cached code with where an S3's MMU maps it |
| what takes a game's frame beside the game (S3) | `moy_steal`: `python3 tools/frame_steal.py --board tdeck --cart "..."` on a bench image built with `MOYBYTE_STEAL_METER=1`: core 1's time by task, interrupts apart, and where the game waited (`native/moy_prof/modmoy_steal.c`) |
| what a page of flash costs from PSRAM (S3) | `moy_prof.xip(addr_or_list, on=True)`: the pages served from a PSRAM copy, or back from flash, while the console runs, so one image A/Bs a placement run against run (`native/moy_prof/moy_prof_xip.c`); the shipped placement is `native/moy_kernel/moy_hot.c` |

Each switch is its own word (`tools/board.py X tail 5 --send "verbs on"`), armed
at install so an unarmed frame carries no wrapper.

## Settled — do not re-attempt

`docs/perf/levers.md` is the list: the frame budget model, what shipped (with
its commit), what was tried and reverted, what was retired and what is still
open. Board-specific verdicts (the PPA scale-only verdict, sprite batching on
the PPA) are in `.claude/rules/boards.md` and §6 of the strategy doc.
