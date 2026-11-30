# #77 — Performance: native-gap lever roadmap (frameskip / -Ofast / SRAM working set / moy_gfx IRAM / dual-core)

- **State:** OPEN
- **Labels:** tracker, area:perf, maturity:device, build:device
- **Author:** nikola-j
- **Created:** 2026-07-09
- **Updated:** 2026-09-21
- **URL:** https://github.com/moybyte-org/moybyte/issues/77

## Description

Tracking issue for the performance-lever roadmap that came out of the 2026-07-09 investigation (P4 bring-up + the "are we behind a NES?" thread). Full analysis + reasoning lives in **`docs/perf_native_gap_v1.md`**; living per-cart numbers stay in #66 (T-Deck) and #58 (P4). This issue is just the trackable checklist.

**The headline:** a NES emulator (Anemoia-ESP32) hits 60fps on the *plain ESP32* (240MHz, no PSRAM). So the gap to 60 is technique, not hardware — and none of the levers is "draw sprites faster" (our blitter is already memory-bandwidth-fast; PPA lost ~10× to `spr_batch`, see #58). The taxes are the interpreter, the P4 upscale composite, the desktop, and the imperative clear-and-redraw model (overdraw).

### Measured NULL on the P4 (2026-07-09 A/B — closed, don't re-explore)
- [x] **`-O3` on `moy_gfx`** — **P4: measured null** (in-source `#pragma GCC optimize`; NB cmake `set_source_files_properties` never reaches the linked object — directory-scoped, verified via build.ninja); A/B'd on 4 carts, render slice unchanged. **S3: CONFIRMED by the 2026-07-10 two-flash A/B — one pragma line = −40% render / +50% fps** (Brick Siege no-pragma: 33–36fps render 10.7–15.3ms = the old ledger band, so drift ≈ 0; with pragma: 51–54fps render 6.6–7.4ms; chrome halved too). The S3 kernel is compute-bound where the P4's slice is dispatch-bound — per-board verdicts don't transfer.
- [x] **Game canvas → internal SRAM** — **P4: measured null** (`moy_alloc` `MEMORY_INTERNAL`, fit confirmed via boot log "game canvas: internal (150 KB)"): render slice unchanged, also combined with -O3 — kills the "balanced bottleneck" explanation. Reverted (internal SRAM is wanted for WiFi/audio DMA). **T-Deck: measured CANNOT ENGAGE** — the shipped guard (both ping-pong buffers or nothing + 120KB WiFi reserve) logs `fb=psram free-int=164KB need=420KB`; stays as the self-documenting boot line for a leaner future build.
- [x] ~~**`moy_gfx` in IRAM**~~ — **predicted null on the P4 by elimination** (it accelerates the same C the -O3 A/B just measured as a minor fraction of the render slice); deprioritized without a build. Re-open only if the T-Deck's different profile (SPI flush, smaller cache) motivates it.
- [x] **P4 L2 cache 128→256KB (#159, 2026-07-27)** — the one hardware-config lever that MOVED: Brick Siege busy 15.5→8.0ms, the whole roster at the 60 cap, surface medians −4–20ms. It caches the MP heap's PSRAM working set, i.e. it makes dispatch itself cheaper — the memory half of the dispatch verdict. 512KB does NOT boot (internal/DMA pool 0x101). No S3 equivalent knob examined.
- [x] ~~**`moy_lua` VM `-O3`**~~ — **closed door (#159)**: the dispatch loop itself regresses 2–5% on the P4 RISC-V (fib +4.7%, arith loop +2.1%, ltable flat; ±0.1% across boots). In-source `-O2` pragmas are the AFFIRMED setting, not a leftover. T-Deck leg dropped (no harness; smaller caches make bloat riskier).

**The finding:** with C compute *and* framebuffer bandwidth both accelerated simultaneously and the render slice not moving 1ms, the slice is **MicroPython per-draw-call dispatch** — the #43/#63 T-Deck verdict re-proven on the P4 with hardware levers. Levers that reduce *how often* dispatch runs (frameskip) or make each dispatch *cheaper* (Lua/native #67) are the only render-side moves left.

### Open — API-preserving (do first)
- [x] **Frameskip / decouple logic(60) from render(30)** — **SHIPPED 2026-07-10, both boards** (Settings → FRAMESKIP, default OFF, persisted; P4 serial `skip 0|1`; `tests/test_frameskip.py`): the gate in `Workstation.frame` before the redraw gate, logic-only ticks via `Player.tick(render=False)`. On-glass: P4 Brick Siege logic 55→60Hz / render locked 30 / busy 17.6→9.0ms; Letter Blitz logic 49→60Hz. T-Deck owner feel "looking good". Known trade: doubled logic rate ⇒ ~2× alloc churn ⇒ GC collects ~2× as often (soft ~10s blip in kid mode). **Open product call: default ON vs OFF** — on the fast 2026-07-10 S3 build most carts are near 60 skip-OFF, so OFF stays the default for now.
- [ ] **Dual-core: audio (+input) on core 1** (P4 unwired; T-Deck tried+reverted) — free core-0 time
- [ ] **FPS chip off by default** (both) — ~1ms + cleaner kid UX
- [ ] **Render-overlap: composite ∥ next frame's render** (P4) — ~5ms, would lock 60 on the heaviest carts; needs double game canvas + triple framebuffer + async cadence (higher risk; tearing needs eyes-on-glass). Increment 1 (input-poll overlap) already shipped.

### Open — model / strategic (bigger)
- [ ] **Lua tier (#67)** — the interpreter is the biggest tax (now empirically isolated, see above); more upside on the P4 (no SPI-flush floor in front of it)
- [ ] **Fullscreen game path (P4)** — skip the composite + desktop (the "Quake path"); trades the windowed look + portability
- [ ] **Retained/scanline render (PPU model)** — zero overdraw, the real structural win, NOT API-preserving. Auto version (Fold-2 map cache) tried+reverted; kid-cooperative version = the scroll engine (#54), big where used — lever is making it the default idiom.

See `docs/perf_native_gap_v1.md` for the frame-budget model, the PPA verdict, and why each of these is where it is.

## Comments (8)

### nikola-j — 2026-07-09

2026-07-10 A/B session (P4 on glass): `-O3` on moy_gfx and game-canvas-in-internal-SRAM both measured **null** — individually and combined (render slice ±0.2ms on Battle City / Letter Blitz / Hop Quest / Sky Run). Verdict: the render slice is MicroPython per-draw-call dispatch, not C compute or framebuffer bandwidth. Both reverted; moy_gfx-in-IRAM deprioritized by elimination. Checklist + doc updated. Next lever: frameskip (now promoted — it halves the dispatch tax too).

### nikola-j — 2026-08-22

## Correction: FRAMESKIP is half the LOOP rate, not 30Hz (measured 2026-08-22)

Worth recording here because the claim had quietly gone stale and is repeated in
several places. Frameskip is a **phase toggle** — it renders every second *loop*
frame — so what it yields is half of whatever the loop happens to be doing, not
a fixed 30Hz.

Measured on glass with a game running:

| board | loop | frameskip gives |
|---|---|---|
| Guition S3 | ~40 fps | ~20 fps motion |
| T-Deck | ~55 fps | ~27 fps motion |

The "for 30Hz motion" in its own comment (`runtime/settings_layer.py`) was true
when the loop ran at ~60 and has been an approximation since. Comment corrected
in `1218c2c`.

## A true rate lock now exists next to it, for a different job

#65's two-console lockstep renders on the **shared 30Hz tick** rather than on the
panel's rate — a real lock, because a linked game's world only changes when the
tick advances, so drawing at the panel's rate repainted an identical frame one to
two times in three. Measured: **58 fps solo → 30 fps linked**, half the render
work handed back to the loop.

The two gates deliberately **do not stack**: a linked game bypasses frameskip,
whose whole premise (logic at the full loop rate, render halved) is already false
when logic *is* the 30Hz tick. Stacking them would have produced ~15 fps.

Second-order result worth having on the perf ledger: loop REGULARITY is itself a
lever, not just loop throughput. Freeing that render time cut the lockstep stall
rate from 4.3% to 3.0% of ticks — a late tick is caused by a slow frame, so the
cheapest way to make ticks punctual was to stop doing redundant work on the
frames in between.

### nikola-j — 2026-09-02

## Verdicts from the S3 30 fps program (2026-09-02) — the roadmap's rows, priced on glass

All numbers and the per-operation price list are in #66 (rounds 3–5); this is the roadmap view. Board: T-Deck unless stated, moss moss (a 30 fps PICO-8 port, pure-Lua tick) and dank tomb (60 fps, draw-bound) as the referees.

| roadmap item | verdict | evidence |
|---|---|---|
| **SRAM working set for the VM** | **NEGATIVE — closed.** `set_sram_floor` 48 → 16 KB gave the VM 30 KB more internal SRAM and the tick went 30 → 37 ms: the drivers starve first. | #66 round 4 |
| **moy_gfx / VM in IRAM** | **VM loop yes, +10 %.** `luaV_execute` + the `luaH_get*` lookups + `luaD_precall/poscall` (~11 KB) in `.iram1`: tick 30 → 27 ms, dank tomb render 33 → 27. Flash and PSRAM share the S3's MSPI bus, so instruction fetches waited behind data. Extending it to the collector measured within noise and was dropped. | `600810c` |
| **-O3 / -Ofast on the VM** | still null (prior verdict stands; the tick is PSRAM-latency-bound, not compute-bound). | |
| **Frameskip** | not applicable to these carts: the p8 shim runs update and draw inside one tick, so there is no render to skip; for a 60 fps cart the shim already does PICO-8's own two-ticks-per-draw. | #217 |
| **Dual-core** | **OPEN, and now the biggest remaining lever.** MicroPython lives on core 1, core 0 runs only the flush feeder; the cart tick is a C call that touches only its own memory, the game canvas and the input snapshot, and the fold snapshots the frame before compositing — so the next tick can overlap chrome + input + flush kick. Frame ≈ max(tick 27, console 10) instead of 41 ms → ~30 fps for moss moss. Caveat: one PSRAM bus (the P4's core-1 worker bought nothing for a bandwidth-bound composite); a latency-bound interpreter should interleave better, A/B before keeping. | |

**New rows the program added (all shipped):** the flush scale fold on both S3 boards at any integer scale (composite 5.1 → 1.5 ms T-Deck, 11.5 → 1.5 ms Guition; petal quest 34 → 62 fps on the Guition); every p8 draw verb one C call into the machine (`pset` 8.5 → 2.6 µs, `rectfill` 15 → 4.6, `spr` 18 → 10.6, `print` 26 → 14.5); a small-object pool under `l_alloc` with free-list heads in SRAM and chunks that go back (`{}` 9.7 → 3.3 µs, a two-field table 21 → 8.3; the IDF heap's ~9 µs malloc was the cost); integers formatted without snprintf; the porter's hot paths in C and one call per native bit operator.

**What is left on the S3 for a 30 fps moss moss:** the tick is 27 ms of the cart's own Lua inside its entity loops, chrome 5–6, loop ~4. Cheap: the fold's scratch snapshot (1.5 ms), the router/perf layer (~3.5), the loop's input poll and #69's I2C stalls (~4). Structural: the dual-core overlap above. Before anyone writes a Xtensa JIT: read the Xtensa perf counters for a tick (icache misses / dcache misses / retired instructions) — a template JIT only helps if retired instructions dominate, and today's evidence says memory does.

### nikola-j — 2026-09-11

## 2026-09-11 — two entries in `perf_native_gap_v1.md` corrected by measurement

### §3.1's 3DS calibration is WITHDRAWN

It read: *"FAKE-08 benchmarks against an old 3DS at 268 MHz ARM11 against our
240 MHz LX7, and plays many carts — so the gap here is not silicon."*

That does not survive its own source. **No fps figure for FAKE-08 exists** — not
in its README, not its wiki, not its tracker. The README says close to the
opposite of what was inferred:

> "Performance is not great on Old 3ds systems. Some games may experience
> slowdowns on the faster consoles as well."

and explains why in the next sentence:

> "Pico 8 lists a raspberry pi 1 with a 700 MHz ARM11 professor as minimum spec,
> and the old 3DS's CPU is 268 MHz ARM11"

— **38% of PICO-8's own stated minimum.** "Plays many carts" traced back to
"Many games should be playable regardless", a hope immediately following a
disclaimer, which the doc promoted to a benchmark. jtothebell/fake-08#155 has
users reporting carts running at "less than quarter of the speed they're
supposed to play at" on comparable low-end ARM.

What would calibrate it: run ONE corpus cart (moss moss, the logic-bound
referee) on a stock FAKE-08 build and read its rate. Until someone does, the
comparison says nothing in either direction.

**The fix32 half of §3.1 is untouched and still stands** — it was read straight
out of z8lua's `luaconf.h` (`#define LUA_NUMBER z8::fix32`) and never depended
on the 3DS at all.

### And the conclusion it carried is contradicted

The S3's core declares `XCHAL_HAVE_PREDICTED_BRANCHES 0` and
`XCHAL_HAVE_SPECULATION 0`. `perfcnt` (#66) prices that at **4.66 bubble cycles
per taken branch, 330k taken branches a frame, 17.6% of moss moss's update**,
while the 3DS's ARM1176 predicts branches. **Silicon IS part of the gap**, and
an interpreter — a taken indirect branch per opcode — is the worst case for the
part we lack.

### §9's JIT gate is ANSWERED, not pending

It read *"a template JIT only pays if retired instructions dominate a tick, and
the evidence says memory does."* That evidence was four null levers, which is an
elimination. The counters have now been read: moss moss `_update`, retired
instructions **51.6%**, branch bubbles **17.6%**, data stalls 18.1%, instruction
stalls 7.1%, reg-dep 4.6% — ~99% accounted, with two controls (the Guition S3
reading the same profile from a different flush architecture; the whole Lua heap
forced out of internal SRAM costing 1.6%) saying it is the VM's profile and not
the board's. Full numbers and the caveats in #66.

**Kept deliberately small:** this removes the reason a JIT was ruled out. It does
not make one a good idea. Nothing portable exists to adopt either — no Lua JIT
has an Xtensa backend, and LuaJIT's RISC-V work targets RV64 where the P4 is
RV32; LuaJIT is also Lua 5.1 against our 5.4 + `LUA_32BITS`, and its interpreter
is hand-written assembly per architecture, so the entry fee is two assembly
interpreters before any JIT exists. What we DO already ship is MicroPython's
`asmxtensa.c` and `asmrv32.c` emitters (`MICROPY_EMIT_XTENSAWIN`/
`MICROPY_EMIT_RV32` are both 1), which is the one part no Lua JIT has.

### The ranked levers, restated by what the counters allow

Every remaining lever now has one shape — **run fewer opcodes, or take fewer
branches inside the ones that run**:

1. **Branchless hot opcode bodies.** `lvm.c` compiles to 377 conditional
   branches against **3** hardware `LOOP`s and 19 branchless ops, where the
   raster kernels at `-O3` get 44 and 85. The ISA has `MIN`/`MAX`/`CLAMPS`/
   `ABS` and `MOVEQZ`/`MOVNEZ`/`MOVLTZ`/`MOVGEZ`. A day's experiment, measurable
   with `perfcnt taken`.
2. **Opcode fusion / superinstructions.** One implementation for both ISAs, no
   IRAM cost; each fused pair deletes a dispatch worth 4.66 cycles.
3. **The porter's `_BARE_OPS` work** — deletes whole call sequences (dank tomb
   makes 1,112 bit-verb crossings a frame).
4. **A template JIT**, if 1–3 do not reach. Scope it as one opcode class on one
   board and check the curve before committing to two backends and an IRAM
   budget fight: `.iram0.text` is already 125 KB and PSRAM instruction fetch is
   not enabled, so a code cache competes for the scarcest resource on the S3.

**Closed by mechanism rather than by null:** IRAM placement, SRAM-heap
placement, `-O3`, and anything cache-tuning shaped.

Doc commit `b64be35`; instrument `9cff924`, decomposition `cab72ed`. Refs #66.

### nikola-j — 2026-09-20

## The inherited-default sweep (2026-09-20) — one lever shipped, one declined, one axis opened

Prompted by a Reddit post on an ESP32-C6 Doom port ([DIABLITO](https://github.com/aedile/DIABLITO)) whose single biggest speedup was defining `NDEBUG`, because ESP-IDF builds with `assert()` live by default and its texture decoder asserted per pixel — 37% of CPU.

**That specific one is already banked**, and not by us: all five boards inherit `CONFIG_COMPILER_OPTIMIZATION_ASSERTIONS_DISABLE=y` from MicroPython's `ports/esp32/boards/sdkconfig.base`, our own C has zero `assert()` calls, and vendored Lua's are compiled out. The Python-tier twin is banked too — frozen bytecode compiles at `opt=3`, which drops `assert` statements, while on-device cart compilation stays at opt 0 so kid error messages keep line numbers.

### But the question it implied had never been asked

`docs/perf_native_gap_v1.md` §5 said the build-tuning chapter was closed on both boards. That was true of **IDF knobs we tuned** and silently false about a different set: the options **MicroPython's `sdkconfig.base` sets for a generic 4MB board**, which every Moybyte board then inherits. Nobody had swept those. It was not empty.

### `CONFIG_SPI_MASTER_ISR_IN_IRAM` — and it split the two S3 boards

`sdkconfig.base` turns it off under a comment reading "To reduce IRAM usage", which put the panel flush's done-ISR (`spi_intr`) in flash on both S3 boards — the ISR that `moy_flush.c`'s header says paces the feeder between bands.

A/B'd on glass, Brick Siege, 4–5 runs per side, post-flash settling runs discarded:

| board | fps | worst frame | render | IRAM cost | internal free | verdict |
|---|---|---|---|---|---|---|
| T-Deck | 51 → 52 | **48 → 51** | 10 → 9ms | 7,932 B | 122 KB | **SHIPPED** |
| Guition S3 | 47 → 47 | 46 → 46 | 9 → 9ms | 7,908 B | **37 KB** | **NULL — declined** |

Same SoC, same option, opposite answers — and this one has a mechanism rather than a shrug. **The Guition runs its flush on a core-0 feeder task, off the VM's core**, so a done-ISR in flash costs the VM nothing there; on the T-Deck the feeder and the VM share a core, so every band completion is a flash-miss window. That is the same core-topology difference §9 already uses as its control when reading the perf counters.

**So the lever's precondition is core topology, not the chip.** Any third board needs its own A/B. Both fragments carry their numbers; the Guition's is written as a decline so it is not re-proposed.

Two things worth keeping about the measurement itself:
- The win is in the **tail, not the average** — +1 fps median but +3 on the worst frame. A mean-only read would have called this noise.
- The cost is **~7.9 KB, not the ~2–4 KB the option reads like**, because it also selects `GDMA_CTRL_FUNC_IN_IRAM`. Verified against the hazard the T-Deck's WiFi block warns about: WLAN active still leaves 79 KB internal free / 38 KB largest, `scan()` answers, on-glass 15/15 (Guition 18/18).
- The `worst` column is **unreliable for the first ~2 runs after a flash** (44, 44, then 51, 52). Discard them or they contaminate whichever side got flashed last.

### Three taken on merit, measured frame-neutral

- **`-DNDEBUG` was missing on the usermod copy that actually links.** Usermod sources compile twice; the `__idf_main` copy carries the flag and never links, the `micropython.elf` copy links and did not. So every `mp_obj_is_type()` guard in a usermod stayed a live `__assert_func` path in an image whose `py/vm.c` already had NDEBUG. Fixed in the staged-cmake generator, so it reaches every board. Tiny — take it because it is free, not because it moves a number.
- **`CONFIG_PM_ENABLE` was on with no user at all** — no `machine.freq` setter, no sleep, no `esp_pm_*` call in the tree, and neither DFS nor tickless idle set, so no scaling ever happened. What remained was `esp_pm_lock_acquire`, a spinlock critical section per SPI transaction. Now off on both S3 console boards.
- **`CONFIG_SPIRAM_MEMTEST`** tested 8 MB of octal PSRAM every boot on the three S3 boards; both P4s already ran without it. Inherited asymmetry, closed.

### Confirmed already-optimal (don't re-audit)

Both P4 boards run `CACHE_L2_CACHE_256KB` (the Guition P4 did inherit #159). P4 CPU has no 400 MHz option in this IDF — absent, not untaken. Caches, PSRAM and flash speed at ceiling on every board. Computed-goto, `LOAD_ATTR_FAST_PATH`, `MAP_LOOKUP_CACHE`, `MPZ_BITWISE` all on. Heap poisoning, tracing, apptrace, runtime stats all off.

### Still open from this sweep

- **`VM_MAX_STATE_ON_STACK` is stock at 11 words** and is plausibly the biggest of the lot. A Python frame over ~11 machine words heap-allocates on *every call*; #63 measured `9 µs` vs `1536 µs`/call warm for exactly this, then fixed only the single hottest function by replacing it with a C callable. The rule still binds every other Python function. Untested — and it fits §9's standing diagnosis that the S3 pays for calls and allocations, not raster.
- `PM_ENABLE` still to apply to the two P4s and the Zero.
- Web runner compiles every TU at `-Os` with our `-O3` pragmas inert under clang, and is on `REPR_A` double floats — the float-boxing tax REPR_C removed on the boards, unmitigated in the browser. Separate toolchain, separate verdicts.

### A named absence: we cannot profile the whole image

DIABLITO's other transferable idea is a **2 kHz PC-sampling profiler** (sample `mepc` from a timer ISR, symbolize offline), which is what told them `draw_patch_columns` was 37% of CPU.

We have nothing equivalent. `LUAPROF` samples on a VM instruction count and sees Lua functions only; `VERBS` times C verbs; `PERFCNT` reads CPU counters. None attributes time across the whole image — IDF driver code, VM internals, the collector, our kernels, the flush path — in one profile. Two reasons that matters here: §9 names an unattributed **~10 ms around the tick** on the S3, and LUAPROF **cannot see the collector by construction** (it runs in the allocator, not as counted instructions) — which is why #107 was found by reasoning rather than measurement.

Recording it as a roadmap absence rather than a bug. Being built now, starting on the T-Deck (`mepc` is RISC-V and ports straight to the P4s; the S3s are Xtensa and need the interrupted PC read differently — and the S3 is where the unattributed cost lives).

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-09-20

## The profiler absence above is closed — `moy_prof`, both architectures (dev `c0fb6af`)

Built and working on the T-Deck (Xtensa) and the Waveshare P4 (RISC-V). `tools/prof_sample.py --board tdeck --cart "..."`, `--frame 1` to attribute to the caller instead of the callee.

**The S3 half was settled with evidence, not a guess.** `mepc` is exact on the P4. On Xtensa there is no equally clean read at interrupt level 1 — the level-4 vector that does `rsr a0, EPC_4` is IDF's interrupt watchdog (`CONFIG_ESP_INT_WDT=y`), and level 5 means our own assembly vector. So it walks the windowed-ABI save areas, records six frames, and the first capture was symbolized to find out which one is the interruptee:

```
[0] gptimer_default_isr   [1] _xt_lowint1   [2] THE INTERRUPTEE
```

That index is exported as `moy_prof.SELF` (2 on Xtensa, 0 on RISC-V) so no caller has to know which machine it is on; `dump()` stays raw so the layout remains checkable rather than becoming folklore.

**Cost, measured before trusting any of it:** at 1000Hz the median fps does not move on Brick Siege (59 armed, 59 disarmed); 2000Hz costs ~2fps. 1000 is the default for that reason.

### It priced two things on its first real captures

| capture | reads |
|---|---|
| Brick Siege Lua, T-Deck | `moy_fill` 26% · `moy_spr` 21% · **`mp_map_lookup` 11–13%** · `moy_fill_aligned` 7% · `qstr_hash` 3% |
| Brick Siege, P4 | `esp_cpu_wait_for_intr` 37% (idle) · **`gc_alloc` 12–15%** · `mp_map_lookup` 9% · **`vPortExitCriticalMultiCore` + `vPortClearInterruptMaskFromISR` ≈ 10%** |

Two leads, both pointing back at this issue's own open list:

- **`mp_map_lookup` at 11–13%** puts a number on `MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE` (still stock at 128, one shared `uint8_t[128]` across every map in the system). 384 bytes of RAM to quadruple it.
- **~10% of the P4 inside FreeRTOS critical-section exit paths** — and `esp_pm_lock_acquire` is one of those. `PM_ENABLE` has so far only been turned off on the two S3 boards; the P4 still carries it.

### One claim narrowed rather than confirmed

The motivation above was that LUAPROF cannot see the collector by construction. What these captures actually show is the **allocator** — `gc_alloc` at 12–15%, plus `gc_get_ptr_area` — which LUAPROF genuinely cannot attribute. I have **not** yet caught a `gc_collect` pass in a sampling window, so "sees the collector" is demonstrated in kind and not yet in the specific. Worth a longer capture on an allocation-heavy cart before anyone quotes it as proven.

Caller attribution is Xtensa-only today: the P4 samples `mepc`, which is exact but one frame deep, so slot 1 is deliberately left zero rather than filled with `mscratch` — which would symbolize plausibly and mean nothing.

Not yet run on the Guition S3, which stages it. The Zero denies it (no frame, no cart, no console loop, least internal SRAM, 8MB flash where every module is spent twice).

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-09-21

## The three open items from the sweep are closed: one declined with numbers, one finished, one profiled

### 1. `VM_MAX_STATE_ON_STACK` — DECLINED, and the reason is structural

This read like the biggest lever left. Four configs on T-Deck glass, Brick Siege (a Python cart), 3–6 runs each, with the wide-frame recursion ceiling bisected on the board at each:

| threshold / VM task stack | median fps | worst | wide-frame recursion depth |
|---|---|---|---|
| **11w / 16KB (stock)** | 52 | 48–51 | 45 |
| 16w / 16KB | 52.5 | 51.5 | — |
| 32w / 16KB | **54** | 52 | **29** |
| 32w / 24KB | 52.5 | 52 | 52 (−8KB internal SRAM) |
| 64w / 16KB | 53.5 | 53 | indistinguishable from 32w |

**The gain and the cost are one mechanism.** Frames moving from the gc heap to `alloca` is what buys the fps *and* what eats the recursion ceiling. Raising the task stack to compensate buys the depth back and hands the median gain straight back (54 → 52.5) — which is §9's *"more internal SRAM for the VM's DATA: slower — the drivers starve"* arriving again, because the VM task stack is VM data.

Best case is 0.7ms/frame — this repo's own sub-millisecond wall — against a third of the recursion headroom on a console children write code for. Declined by the owner with the table in front of him. `docs/perf_native_gap_v1.md` §6 carries it so it is not re-explored.

What survives in every variant, and the only reason to re-open it: **the worst frame improves 48–51 → 52.** Tail latency, not the median, with new arithmetic. Deep recursion is safe at every threshold — clean `RuntimeError` from `mp_cstack_check()`, never a crash, verified on glass.

### 2. `PM_ENABLE` — finished on the last three boards (`c8259bb`)

All five boards now run without it. **And a hypothesis of mine died here, killed by the meter that raised it.** `moy_prof` had put ~10% of the P4 inside FreeRTOS critical-section exits, and `esp_pm_lock_acquire` is one of those — so removing PM looked like it should move that number. Re-profiled on the same cart afterwards it did not: 7.5% + 3.0% against 6.8% + 3.7%, the same ~10.5% rearranged. Those critical sections are FreeRTOS's own locking. **PM removal is dead-machinery removal, not a perf lever, on any board** — worth stating plainly so nobody quotes it as one.

Verified on glass after flashing: P4 32/32, Guition P4 24/24, Guition S3 18/18, T-Deck unchanged. The Zero has no suite; its boot line shows it reaching the OTA manifest over TLS.

### 3. The Guition S3 is profiled, and the boards disagree about the allocator

`moy_prof` now runs on four boards. Brick Siege, frame = the interrupted function:

| symbol | T-Deck | Guition S3 | P4 |
|---|---|---|---|
| `mg_fill_run` | 28.7% | 28.6% | 5.9% |
| `mp_map_lookup` | 20.4% | 13.4% | 10.0% |
| **`gc_alloc`** | **1.2%** | **11.5%** | **12.5%** |

The `gc_alloc` spread is the interesting one and I am **not** going to explain it from one capture each — the T-Deck is the outlier by an order of magnitude on the same cart, and that is either a real allocator difference between the boards or an artefact of how these three captures were taken. Flagging it as a question, not a finding.

### What this leaves at the top of the open list

**The map-lookup cache, now with a price instead of a guess.** `mp_map_lookup` is 10–20% of samples on every board profiled, and `MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE` is still stock at 128 — one shared `uint8_t[128]` indexed by qstr across *every map in the system*, for a console running a shell, a WM and a cart at once. 384 bytes of RAM to quadruple it, one `#define`, no semantic change. It has moved into §6's open table for that reason. Untested.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-09-21

## The map-lookup cache is shipped, in two halves — and the half everyone would have tried first is null on its own

`moy_prof` priced `mp_map_lookup` at 10–20% of samples on every board. Chasing that turned up two things wrong with MicroPython's map-lookup cache on these builds, and the A/B says they only pay **together**.

**1. The index was aimed for REPR_A.** `py/map.c` picks the cache slot as `index >> 2` — "shift down by two to remove the tag bits", which is REPR_A's qstr layout. Every console board runs REPR_C, where a qstr is `(q << 4) | 6`, so after `>> 2` two bits are constant for every qstr key and the 128-slot table offered attribute, global and method lookups **32 slots**; a gc-pointer key reached the same 32. Fixed with a guarded sed in the shared build half (`moybyte_patch_map_cache_for_repr_c`), coupled to the REPR_C patch so the REPR_A Zero never takes it.

**2. The table is too small for a shell + WM + cart.** `MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE` 128 → 512, 384 bytes of `.bss`, one define per console board's `mpconfigboard.h` with its verdict beside it.

Brick Siege, diag on, three runs a side, same session per board. Share = `mp_map_lookup`'s slice of PC samples:

| arm | T-Deck fps / worst / share | Guition S3 | P4 | Guition P4 |
|---|---|---|---|---|
| stock | 51.5 / 49–52 / 20.1% | 47 / 42–47 / 13–17% | 55.5 / 54–56 / 10–13% | 56 / 48–55 / — |
| re-aimed index, 128 | 52 / 47–52 / 20.3% | 48 / 46–48 / 17.3% | 55 / 49–55 / 12.8% | — |
| re-aimed index, 512 | **55 / 52–54 / 17.5%** | **49 / 46–48 / 15.1%** | **56.5 / 55–56 / 11.7%** | **56.5 / 53–56 / 13.9%** |
| re-aimed index, 1024 | 54.5 / 48–54 / 18.2% | — | — | — |

Three decisions fall out of that table, all recorded in §6 so nobody re-runs them:

- **The re-aim alone is null** on all three boards it was tried on. 32 → 128 reachable slots moved neither the frame nor the sampled share — the hot set is well past 128.
- **The size alone would be the same null** by arithmetic (512 under the old index is 128 reachable), so "just bump the define" was never going to show anything, which is probably why upstream's 10–15% claim never reproduced for anyone on REPR_C.
- **1024 buys nothing over 512.** 512 is the knee.

The step shrinks across the table for a reason the profiles give: the lookup is a smaller share of each board's frame. The S3 boards spend 8–10% in `gc_alloc` where the T-Deck spends 1%, and the Waveshare P4 is 38% idle in this cart. On both P4s the median's step is inside the noise and the worst frame is what moves (Guition P4 48 → 53). It ships there anyway: 384 bytes on 32MB boards, with the meter and the probe moving exactly as on the S3s.

**The mechanism was checked directly, not inferred.** `tools/map_cache_probe.py` (new) times instance-attribute lookups against the number of distinct names in the hot set. Fits the reachable slots: ~0.55–0.7 µs a lookup on the S3s, 0.34 on the P4s. Overflows them: ~1.2 µs (0.66 on the P4s). At 512 the 160-name set no longer overflows, and on the stock Guition P4 image the cliff was already there at **100 names** — the 32-slot arithmetic showing on glass. `experiments/state_verb_cost/README.md` had recorded exactly this thrash as an unproven hypothesis a month ago; it now points here.

**What the remaining 17.5% on the T-Deck is, as a reading and not a finding:** misses that no capacity fixes. A method call looks the name up in the instance dict (miss) before the class dict (hit), a builtin call misses globals before hitting builtins, and the cache keys on the name alone, so each of those pays the full hash-and-probe every time. `qstr_hash` + `find_qstr` (the hash of a miss) went 5.4% → 4.1% and no further. That is a structural question about `mp_load_method`, not a cache size, and it is not in the open table because it is unmeasured.

Verified on glass after the settled images went on: T-Deck 15/15, P4 32/32, Guition S3 18/18, Guition P4 24/24. The Zero declines both halves in writing (REPR_A, no cart; its header says so). Image sizes are unchanged — the table is `.bss`. The T-Deck's diag-off roster is re-measured in #66's body (Brick Siege 57.5 → 60, Letter Blitz 52 → 55.5, Star Catcher 60 → 62; the paced and capped rows unchanged).

One tool bug surfaced by the session and fixed with it: every measurement tool ended a run with a bare `ws.exit()`, which on a windowed board with no cart up pops the DESK — six failures in the Guition P4 suite from one leftover, invisible on the Waveshare only because its fixture resets it at open. `P4Board.leave_cart()` asks the board first and every tool takes it; the rule is in `.claude/rules/testing.md`.
