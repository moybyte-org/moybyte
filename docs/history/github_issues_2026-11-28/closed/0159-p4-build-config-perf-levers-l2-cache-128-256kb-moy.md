# #159 — P4: build-config perf levers — L2 cache 128→256KB + moy_lua VM -O3 (the axis nobody examined)

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, area:carts, area:p4, build:device
- **Author:** nikola-j
- **Created:** 2026-07-26
- **Updated:** 2026-07-29
- **Closed:** 2026-07-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/159

## Description

Two **build-configuration** levers that have never been A/B'd, found by auditing our resolved sdkconfigs after reading [PURR OS](https://github.com/pastorcatto/purr-os-esp32)'s `DP8_CHECKLIST.md` — a T-Deck Plus perf hunt whose single biggest win (3.3× median frame time) was discovering the whole firmware was still built at the IDF's default `-Og`. Their two lessons are the reason for this issue:

> *"Six findings were derived from reading source before anyone asked what flags that source was compiled with — and the flags were worth more than all of them together."*
>
> *"It surfaced from an off-hand question about IRAM, not from the plan. The plan's own ordering would never have reached it."*

## Already verified — do NOT re-check

Our builds are **not** carrying PURR's `-Og` bug. Confirmed two ways: the generated `sdkconfig`, and the real `FLAGS` lines out of each `build.ninja`.

| | T-Deck (S3) | P4 |
|---|---|---|
| Global | `COMPILER_OPTIMIZATION_PERF` (-O2) | `COMPILER_OPTIMIZATION_PERF` (-O2) |
| CPU | 240 MHz | 360 MHz |
| PSRAM | OCT @ **120 MHz** | HEX @ **200 MHz** |
| Flash | 120 MHz | — |
| Cache | 32 KB I / 64 KB D / 32 B line | L2 **128 KB**, 64 B line |

Per-file from ninja: `py/vm.c`, `modmoy_gfx.c`, `modmoy_ppa.c`, `modmoy_dsi.c`, `lua/lvm.c` and the IDF components all compile at `-O2`. Nothing sits at `-Og` or `-Os`. `build.sh`'s `MOYBYTE_EXTMEM_SPEED=fast` block already pushes both external memories to 120 MHz with a written rationale and a `stock` bisect escape — ahead of PURR, which is still at 80 MHz there.

So there is no free 3× on this axis. What follows are the two knobs that axis *does* still leave open.

---

## Lever 1 — P4 L2 cache: 128 KB (IDF default) → 256 KB

`boards/MOYBYTE_P4/sdkconfig.board` sets PSRAM speed, flash size, partitions, DSI ISR placement and NimBLE buffers — and never touches cache. So L2 is at whatever IDF defaults to:

```
choice CACHE_L2_CACHE_SIZE          # esp_system/port/soc/esp32p4/Kconfig.cache
    default CACHE_L2_CACHE_128KB    # <-- what we run
    config CACHE_L2_CACHE_128KB / _256KB / _512KB
```

**Why it's motivated here specifically.** The drag path's dominant cost is the full-screen ~1.2 MB backdrop restore, and #58 already establishes that it is **PSRAM-bandwidth-bound and not PPA-helpable** — a 1:1 copy measures ~identical CPU vs PPA (~26 ms). Every accelerator lever on that copy is closed. Doubling the cache in front of the PSRAM is the one remaining move that isn't an accelerator.

**The trade, so the A/B is honest:**
- L2 is carved out of the P4's internal L2MEM pool — 256 KB costs ~128 KB of SRAM that the MicroPython heap and our DMA buffers compete for. A boot-time free-heap delta belongs in the result.
- 512 KB **forces** a 128 B line (the 64 B option `depends on` 128/256 KB). Cuts both ways: better burst efficiency on big sequential copies, worse on scattered access. Test 256 KB first; only try 512 KB if 256 KB moves the number.
- It will not help the DSI scan-out, which streams past the cache.

## Lever 2 — `moy_lua` VM: `-O2` → `-O3`

The vendored Lua sources carry `#pragma GCC optimize("O2")` in every file. Since the global build is *already* `-O2`, **those pragmas are currently no-ops that pin the VM shut** at exactly what it would get anyway.

**Why this is not the #77 `-O3 moy_gfx` null re-run.** That A/B concluded the P4's render slice is **MicroPython per-draw-call dispatch**, not C compute — which is why accelerating `moy_gfx`'s C moved nothing. The Lua VM *is* the dispatch. `lvm.c`'s computed-goto interpreter loop is exactly the tight-switch code `-O3` helps, and #77 names "make each dispatch cheaper (Lua/#67)" as one of the only render-side moves left. Different slice, different prediction.

Start with `lvm.c`, `ltable.c`, `lapi.c`. Costs flash — record the size delta.

**Note the #77 build gotcha:** must be an **in-source pragma**. cmake `set_source_files_properties` is directory-scoped and never reaches the linked object (verified via build.ninja).

---

## Correction to fold into CLAUDE.md

The recorded premise *"the vendored lua sources carry in-source `-O2` pragmas (usermods compile at `-Os`, which halved the VM)"* does not match what the build resolves to today — user C modules pick up `-O2` from the global setting like everything else. Two consequences worth having written down:

- the `moy_lua` `-O2` pragmas are currently inert (see Lever 2);
- the `moy_gfx` `-O3` result is an **O2→O3** result, not O3-vs-Os — which makes the measured S3 A/B (Battle City 33–36 → 51–54 fps, render −40%) a *stronger* finding than the note implies.

## How to measure

**One change, one measurement.** Two flags, two flashes, never combined until each is separately attributed.

Use the #156 on-glass harness (`MOYBYTE_P4_PORT=/dev/ttyACM0`, `tools/p4_autotest.py`):

- `drag 120` for the window-drag path — the lever-1 target (baseline: 30 fps locked, #58)
- `run brick_siege` / `run sakura_lua` / `run hop_quest` for the game path (baseline: BC 56, most carts ~60)
- `sakura` vs `sakura_lua` for lever 2 — the bit-identical parity twin makes the Python/Lua delta measurable without confounds
- boot free-heap + `dist/p4/moybyte_p4.bin` size delta on every build

Harness gotchas (from #156): wait for `REMOTE drag done` before the next command; PERF's `wmr/wmw/wms` are last-sample values that go **stale** when their pass stops running (a repeated constant means "not running", not "unchanged"); allow ~10 s after a first `open picker` at a new size for cover pop-in.

**And heed PURR's F12** — the most transferable thing in their doc. Their Step 0 instrument was a per-frame `ESP_LOG` above a threshold, wrong two compounding ways: it was a **censored sample** (never observed a fast frame, so every "median" was the median of slow frames only, and a uniformly-mediocre build *scored better* than a fast-majority-plus-stalls build), and it **perturbed what it measured** (~5 ms of blocked render task per synchronous UART line, taxing whichever build it judged worse). Fixing the instrument revealed the real problem was never slow rendering — it was a cliff: 92% of frames under 8 ms, ~6% at 200–400 ms eating ~80% of wall time. We have the same trap available to us: keep **PERF DIAG** and **DIAG SD LOG** off the measurement path except where deliberately sampled, and compare distributions, not a threshold-triggered median.

## Done when

- [ ] L2 256 KB A/B'd on glass: drag fps, game fps, free heap — kept with numbers, or reverted with a recorded verdict
- [ ] (only if 256 KB pays) 512 KB / 128 B-line A/B'd
- [ ] `moy_lua` `-O3` A/B'd via `sakura_lua` parity twin — kept or reverted with a verdict + flash-size delta
- [ ] T-Deck leg of lever 2 noted as a follow-up (that board has no serial harness — #156 has no T-Deck equivalent, its USB-CDC RX is dead under the desktop), or explicitly dropped
- [ ] Whichever way each lands: result into #66 / #58, `-Os` line corrected in CLAUDE.md, `make sync-issues`

Nulls are results here — #77's value is largely its list of closed doors, and both of these should end up on one side of that list explicitly.

## Comments (2)

### nikola-j — 2026-07-27

## Both levers A/B'd on glass (2026-07-27) — lever 1 KEPT (L2 256KB, and it's big), lever 2 REVERTED (-O3 is a measured regression)

Method: one change per flash, per the protocol. Identical measurement passes per build over the #156 harness (`P4Board`): boot heap probe, then per-cart fps (`run battle` / `letter` / `sakura` / `sakura lua`, one board reset between carts so a game never presents into a leftover window), then `drag 400 6` on the settings window and `drag 300 6` on the make window. All fps/busy from the PERF sampler with **`diag 0`** (the shipping path; `busy` = mean work-ms/loop, the honest number at the 60fps cap). Baseline = `4b35801`.

⚠ These diag-0 absolutes do NOT cross-compare with the ledger's historical numbers: the settings-window drag reads 58.7fps here vs the ledger's diag-1 42.8 — the FPS chip + wm-timer passes tax every drag frame. Within this session all arms are same-procedure, so the deltas are clean.

### Lever 1 — L2 cache 128 → 256KB: KEPT

| scenario | 128KB (baseline) | 256KB | rep2 (2nd boot) | Δbusy |
|---|---|---|---|---|
| Battle City, fullscreen | 60.3fps / 15.5ms busy | 61.7 / **8.0ms** | 61.4 / 8.1 | **−48%** |
| Letter Blitz | 57.1 / 17.0 | **60.0** / 16.0 | 59.7 / 16.2 | at cap now |
| Sakura | 59.0 / 16.0 | 62.0 / 14.4 | 62.0 / 13.8 | −10% |
| Sakura Lua | 59.0 / 16.0 | 61.9 / 14.0 | 62.0 / 14.2 | −12% |
| settings-window drag | 58.7 / 13.3 | 61.7 / **8.0** | 60.5 / 8.5 | **−40%** |
| make-window drag | 36.0fps / 27.0ms | **39.0 / 22.0** | 39.0 / 22.0 | −18.5% |
| Lua tbl bench (30k store+read) | 31.4ms | **27.4ms** | — | −12.6% |

**Both heaviest carts now sit at the 60 cap with headroom** — Battle City runs 8ms of work against a 16.7ms budget. The desktop working set was simply thrashing a 128KB L2; doubling it recovers ~5–7.5ms on every heavy path. Cost, exactly as predicted: boot IDF heap total 34,152,827 → 34,021,755 = the 128KB carve to the byte; the gc heap (PSRAM) is unchanged; `dsi_underruns=0`; bin size unchanged.

Consequence for the ledgers: **every surface median recorded before this flag predates a 2× L2** — including the ⚠ +12–16ms editor-tab numbers pending bisect and the #58 "Open levers" bandwidth arithmetic (scroll_rect 15.2ms, stamp ~24ms, the ~67MB/s effective-write figures). Re-sweep before optimizing against any of them.

### Lever 1b — 512KB (forces the 128B line): DOES NOT BOOT

```
E (775) main_task: Could not reserve internal/DMA pool (error 0x101)
abort() → reboot loop
```

The 512KB carve starves mainline MicroPython's internal/DMA pool reservation before the VM even starts. Not pursued: shrinking that pool to fit would trade away the DMA-capable SRAM the display/SD paths depend on. **256KB is the max viable L2 on this port.**

### Lever 2 — `moy_lua` VM `-O3` (lvm.c / ltable.c / lapi.c): REVERTED

The sakura parity twin cannot discriminate at the 60 cap (both twins read 59fps / 16ms busy at baseline), so the instrument was a direct VM bench through the `py` probe — `moy_lua.init/exec/call` between desktop frames, min of 5 reps, reproducible to ±0.1% across two boots:

| kernel | -O2 | -O3 |
|---|---|---|
| `fib(24)` (lvm dispatch + ldo call machinery) | 129.1ms | 135.2ms (**+4.7%**) |
| 1M-iteration arithmetic loop (lvm) | 348.6ms | 355.8ms (**+2.1%**) |
| 30k table store+read (ltable) | 31.4ms | 31.3ms (flat) |

fib and the loop execute *inside* `luaV_execute`, so the regression IS the dispatch loop itself — no file subset rescues it. `-O3`'s code bloat loses to cache on this core; the issue's prediction ("computed-goto loops are exactly what -O3 helps") is falsified on this silicon. Flash delta was +2.6KB, for the record. The in-source `-O2` pragmas are now **affirmatively right** rather than an inert leftover — CLAUDE.md's `-Os` premise corrected accordingly.

**T-Deck leg: DROPPED.** No measurement channel exists (the S3's USB-CDC RX is dead under the desktop, #156 has no T-Deck equivalent), and the S3's caches are *smaller* (32KB I / 64KB D), which makes -O3 bloat riskier there, not less. Revisit only if an S3 bench channel ever appears.

### Housekeeping

- The stale-sdkconfig trap **bit during this session**: the first 512KB build silently produced a 256KB image because `build.sh`'s regeneration guard only knew the old override list. The guard now also greps `CONFIG_CACHE_L2_CACHE_256KB=y` (and the sdkconfig.board comment cross-references it).
- Bench kernels for posterity (run via the #156 `py` probe): `fib(n) if n<2 ...`, `for i=1,1000000 do s=s+i%7 end`, `for i=1,30000 do t[i]=i*3 end` + readback, timed around `moy_lua.call` with `ticks_us`.
- Board left flashed with the kept 256KB build: boots to the desk, 0 underruns, idle clean.

Every done-when box is checked; closing.

### nikola-j — 2026-07-27

**Correction to the lever-1 table above:** the device run-grid has no "Sakura" entry (the Python sakura is wallpaper-tier on this store), so `run sakura` substring-matched **Sakura Lua** — the "Sakura" rows are a second measurement of Sakura Lua, not the Python twin. Caught by the full-roster sweep's echo-equality guard. Neither verdict is affected: lever 1's evidence is Battle City / Letter Blitz / the drags, lever 2's is the direct VM bench (the twin was already declared unable to discriminate at the 60 cap). Recorded so nobody reads a Python-vs-Lua parity claim out of that table.
