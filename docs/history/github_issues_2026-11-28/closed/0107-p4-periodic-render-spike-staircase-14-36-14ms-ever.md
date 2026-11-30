# #107 — P4: periodic render-spike staircase (~14→36→14ms every ~10s) — the residual idle stutter

- **State:** CLOSED
- **Labels:** area:perf, maturity:device, build:device
- **Author:** nikola-j
- **Created:** 2026-07-15
- **Updated:** 2026-09-20
- **Closed:** 2026-09-19
- **URL:** https://github.com/moybyte-org/moybyte/issues/107

## Description

**RESOLVED — two causes, one symptom.** The MicroPython half was the Lua upcall
marshaller boxing every integer argument (`43609a9`, 2026-07-27). The half that
outlived it, on the PICO-8 tier, was the **cart VM's own collector**: Lua's
default incremental schedule paces itself against the allocation rate, so a
whole cycle lands inside one frame and the cart pays it as one stop-the-world
pause. `load()` now puts every run on the generational collector. Evidence in
the 2026-09-20 comment.

---

The one stutter source left standing after the 2026-07-15 keyboard/pacing hunt (`59996f7`). Visible in every P4 serial capture of a running Lua cart (Celeste Classic port, title screen AND in-game, hands off): the PERF `render=` column climbs a staircase roughly every 10-11 seconds — e.g. `14 14 14 36 28 21 17 14 14...` — while everything else stays flat (`busy` 15ms, `chrome` 3, `wmw` 48). When the spike lands on a game-tick frame it eats the 16.7ms slot and drops a tick: a small felt hitch every ~10s.

## What it is NOT (all measured on glass, see the session captures)
- NOT the BLE keyboard: neutral-key mash shows zero effect post-fix; the keypress collapse was the `handle_input` dirty-mark, fixed in `59996f7`.
- NOT frameskip aliasing: reproduces with frameskip persisted OFF.
- NOT the p8 shim's pacing: cadence is frame-quantized now; the staircase is in the cart-draw (`render`) slice itself.

## What it was
**The Lua upcall marshaller**, for the celeste-class carts this issue opened on: `lua_to_mp` heap-boxed every integer argument as an mpz, 11,264 B of MicroPython garbage per frame, and the arena's auto-collect was the metronome. Fixed in `43609a9` — the naming pass is the 2026-07-27 session-3 comment.

**The cart VM's own collector**, for the PICO-8 tier, which the fix above did not touch. Lua's default INCREMENTAL collector does work in proportion to what the cart allocates — about a hundred bytes of traversal per byte at the default `stepmul` — so once `pause` starts a cycle it walks the heap several times over inside one frame's worth of churn, and the cart pays the whole cycle as a single stop-the-world pause. `gcstepsize` cannot divide it. `load()` sets the generational collector instead (`native/moycore/modmoycore.c`), where a minor collection traverses only what was allocated since the last one — a frame's worth by construction. Named and A/B'd on glass in the 2026-09-20 comment.

**One verdict in this issue was wrong for four sessions and is worth keeping as a warning.** "NOT the Lua VM's GC" stood here on the strength of #67's Sakura reading — but Sakura is a cart whose Lua heap is too small for a cycle to cost anything, so it could not have shown the effect either way. And the probe that chased the survivor read `gc.mem_free()`, which is `free + max_new_split` and therefore moves with every 8KB chunk moycore's Lua pool takes from `heap_caps` — so the cart VM's allocator read as MicroPython churn and its collector read as a MicroPython collect. `tools/p4_alloc.py`'s DEAD ENDS carries that trap now.

Context: #58 (P4 port ledger), #66 (perf ledger), #67 (Lua runtime), #86 (P4 repaint floor), #217 (the tick model, whose worked example is the same cart).

## Comments (8)

### nikola-j — 2026-07-27

## Major attribution progress (2026-07-27, on-glass, celeste fullscreen 4x view build)

Owner-reported as felt jitter (fullscreen slightly worse than windowed). Per-frame wall-time distributions + spike attribution over the #156 `py` probe:

- **The spikes live in `player.tick`** — spike frames split (frame / tick / composite) = **(177 / 171 / 6)**, (176/169/5), (175/168/6). The composite is flat; the view/bezel work is exonerated.
- **NOT MicroPython GC**: `gc.threshold()` is **-1** on the P4 (auto-collect only on failed alloc), raising it to 8MB changed nothing, and spike frames show `gc.mem_alloc()` GROWING (+17–19KB, no sawtooth drop).
- **The "NOT the Lua VM's GC" line in this issue's body needs revisiting**: that verdict came from sakura (tiny heap). Celeste's Lua world is far bigger, its heap sits OUTSIDE the MP heap (so MP counters are blind to it), and the 150–177ms class smells like Lua 5.4's unbounded ATOMIC phase. But `collectgarbage("generational")` exec'd into the live VM was ~null (spikes>100ms: 3 → 3 per 14s), so it is not settled — the alternative is a cart-side periodic event (scene/visual) allocating through the trampolines.
- **Spike profile varies by scene**: one capture showed rare 150–177ms spikes (~1/2–3s); another showed UNIFORM ~41ms frames with an exactly-repeating +18,256-byte MP alloc (~3/s) — two distinct mechanisms, or one mechanism modulated by game state. The +18,256 constant is a strong fingerprint worth grepping for.
- Windowed-vs-fullscreen "less jitter" (owner): windowed clamps at a uniform 55fps (evenly-paced 30Hz p8 ticks), fullscreen oscillates 57–62 so the fixed-30Hz shim cadence aliases — the same spikes read worse there.

Next steps, sharpened: (1) time `collectgarbage("count")` deltas + a `lua_gc`-step probe inside the VM across a spike to settle Lua-GC vs cart-event; (2) chase the 18,256-byte fingerprint; (3) if Lua atomic GC: manual `collectgarbage("step")` budgeting per frame with auto-GC stopped, A/B'd on glass.

### nikola-j — 2026-07-27

Two more suspects eliminated on glass (2026-07-27, same session as the attribution comment): **(1) serial debug output** — all prints (incl. the unconditional 2s PERF line) muted via a builtins.print no-op during a 14s capture: spikes >100ms identical (2 vs 2, max ~150 both arms). **(2) the keyboard software path** — `keys_to_cart()` verified True in the post-#105 fullscreen world, and a held button + BLE-style level `last_key` adds zero spikes (4 vs 4 >33ms). Still standing after tonight: the ~150ms class lives in `player.tick` with MP-GC, composite, prints and key-dirtying all ruled out — the sharpened next probe is Lua-side (`collectgarbage('count')` delta across a spike; the 18,256-byte MP fingerprint; a real-BLE-radio arm needs the owner's physical keyboard).

### nikola-j — 2026-07-27

## The stutter is a PREEMPTION-CLASS stall, not computed work (2026-07-27, session 2)

Deep-dive with the owner's board. The decisive capture: Lua-side tripwires on every shim verb caught the ~165ms stall **inside `camera()`** (166ms — a verb that sets two gate integers) and separately **inside one `rectfill`** (163ms). A µs-scale verb taking 165ms means the MP task was stalled/preempted mid-verb; every "which code is slow" attribution above was chasing a ghost — the stall lands in whatever happens to be executing.

**Profile, hardened:**
- **Metronomic ~350 frames** (~5.8s): spike frames 278/633/983 in one capture.
- **Cart-conditional**: celeste 3 spikes >100ms per 18s; Python Battle City 1 per 18s; **Sakura Lua ZERO (max 20ms over 1000 frames)** — so the source is not globally periodic console work; something about the heavy carts' execution enables it.
- **Eliminated tonight**: WiFi radio (`WLAN.active(False)` → identical), serial prints (all muted → identical), keyboard software path (gate holds, held-key null), MP-GC (threshold -1, mem GROWS +18,256B across spikes — no sawtooth), Lua-GC (`collectgarbage("count")` FLAT across spikes, generational mode ~null), sheet-atlas rebakes (wrapped, zero), map/draw_object/title segments (all <20ms while the frame spikes 160+).
- Split confirmed first: spike = (frame 172 / update 1 / **draw 163** / composite 6) — but per the camera datapoint, "in draw" just means "where the time was spent when the stall hit".

**Remaining suspects, ranked**: (1) **NimBLE/esp-hosted BLE host task** — the keyboard sits in `state=scanning` on every boot (owner's keyboard asleep), and BLE was NOT disabled by the WiFi-off arm; an untested arm because `bt forget` would destroy the owner's bond — needs a scan-pause knob to A/B safely. (2) A cache/PSRAM-bandwidth interaction only the heavy carts trigger (celeste's 2MB-class working set vs sakura's small one) — e.g. a periodic DSI + PPA + CPU alignment. (3) An esp_timer/hosted-transport periodic at ~5.8s. The 18,256-byte MP allocation on spike frames is still an unexplained fingerprint.

**Next session's first move**: add a `bt pause|resume` dev command (stop scanning WITHOUT touching bonds) and A/B it — cheapest decisive arm. Then, if BLE clears, an IRQ/task-level trace (`esp_timer_dump` via a py probe, or a GPIO-toggle scope trace around the stall window).

### nikola-j — 2026-07-27

## ROOT CAUSE FOUND (2026-07-27, session 2 conclusion): MP auto-collect on gc-arena exhaustion — and every earlier counter-probe was fooled by split-heap accounting

The `gc.mem_free()` per-frame probe settles it:

- Celeste allocates **exactly -11,264 bytes of MP heap per LOOP frame** (every frame, including non-ticked 30Hz-shim frames — so it is CONSOLE/bridge-side, not per-upcall cart churn).
- The gc arena (~2.5MB working area of the split heap) exhausts in ~350 frames → **auto-collect, 160–200ms** (`(191ms, +2,562,720 freed)`, `(200ms, +2,558,304)`) → the metronome.
- Every earlier "not MP-GC" reading was the recorded split-heap trap: `mem_alloc` showed +18KB with no sawtooth across the same frames where `mem_free` shows a 2.5MB recovery. **Trust mem_free deltas, never mem_alloc, on split-heap builds.**
- Sakura Lua immune (tiny churn, arena never exhausts in a session); Battle City intermediate (1 spike/18s ≈ 3× less churn). The camera()/rectfill() "preemption" readings were the collect landing inside whatever ran.
- Fix-preview A/B: pre-growing the heap with a 20MB alloc does NOT stick — `MICROPY_GC_SPLIT_HEAP_AUTO` releases empty segments at collect (post-grow free read 3.4MB), and the one spike that hit swept the bigger transient arena at **359ms**. Dead end as-is.

### The lever, sharpened

The churn constant **11,264 = 11 × 1024 exactly** — one fixed 11KB allocation per frame somewhere in the play path, not an accumulation of small ones. Next session: point `tools/p4_alloc.py`'s per-phase allocation attribution at a celeste frame and name it. If it dies, celeste's churn ≈ sakura's and the collect recedes to once per minutes-scale — the same shape as the deferred-pmem fix. Secondary levers if the alloc is irreducible: none good (threshold tuning doesn't shrink the ~160ms mark+sweep; collects can't hide in 16ms frames; MP GC is stop-the-world).

Eliminated en route tonight, all on-glass: BLE scan (paused via `_manual_hold`, state=idle → identical), DSI underruns (counter 0 across spikes), WiFi radio, serial prints, keyboard software path, Lua GC (count flat), atlas rebakes, cart draw code (all named segments <20ms).

### nikola-j — 2026-07-27

**FIXED (2026-07-27, session 3): the 11,264 B/frame was the Lua upcall marshaller boxing every integer argument — `43609a9` ships the diet, on-glass verified.**

## Naming the 11KB

The session-2 lever ("name and kill the exactly-11,264-byte allocation") resolved in three steps on glass:

1. **EXACT attribution** (p4_alloc probes at a running fullscreen celeste): all ~10.4KB sits inside `moy_lua.call("_draw")`; `_update`'s window allocates **zero**. Python-level skips confirmed: `player._draw = None` → churn 11,417 → 1,324 B/frame.
2. **Lua-side mute bisect** (`moy_lua.exec("rectfill = function() end")` etc. — after two instrument-trap rounds, see below): muting the drawing verbs hits the 1.5KB floor. Census via pmem-smuggled counters: **rectfill 15.1 calls/frame** (snow + clouds), print 1.5, map 1.5 (a no-op — celeste has no engine tilemap!), camera 0.5, pal 0.5.
3. **Per-call split**: `ns['rect'](...)` direct from Python = **0.2 B/call** (closures + canvas + native gate allocate nothing); the same call from Lua = **320 B**. The whole tax was the bridge: `lua_to_mp` used `mp_obj_new_int_from_ll` for every integer arg, which **unconditionally heap-allocates an mpz (~64B with digit storage)** — it never small-ints. ~17 upcalls × ~5 floored p8 coords × 64B = the 11,264. (The p8 shim's `fl()` flooring made every arg an integer — so this was ~pure marshalling garbage.)

## The fix (`43609a9`)

`lua_to_mp` small-ints the 31-bit common case (`mp_obj_new_int`), keeps `from_ll` as the >31-bit fallback (never a p8 coordinate), and returns interned names (`btn("left")`) as qstrs instead of fresh strings. One conversion site; both boards' builds stage the same source (T-Deck flash still pending — the standing deferred item).

## On-glass after (P4, celeste fullscreen)

| metric | before | after |
|---|---|---|
| rectfill upcall | 320 B | **0 B** |
| pmem upcall | 32 B | **0 B** |
| celeste churn | 11.4 KB/frame | **1.6 KB/frame** |
| collect cadence | 1 per 162 frames (~6s metronome) | **1 per 1057+ frames** (60s soak: one 195ms hitch) |

At the real uncapped rate that's roughly one collect per ~27s instead of one per ~4s. The residual ~1.6KB/frame is pointer/diag/print-string territory; the remaining ~195ms collect **cost** (live-set-bound mark-sweep) is a separate lever if minutes-scale hitches ever matter. Sakura-lua's immunity is now fully explained: trivial upcall volume.

## Instrument traps (recorded in p4_alloc.py's DEAD ENDS)

The hunt burned three probe cycles on the tool, not the target — each now pinned in the docstring:
- **Never drill by re-`register`ing wrapped verbs**: the extra garbage makes the split heap release+re-add segments mid-frame and `mem_alloc` jumps by segment-sized phantoms — a no-op verb read as 430KB/call.
- **One-line `py` commands run in a fresh env**: `py import moy_lua` + later one-liners = silent NameError; an entire mute round returned baseline noise. Multi-line pyexec + canary verification.
- **Long sample windows must pump serial**: an undrained host buffer stalls the board's PERF prints → fake 3fps.

Remaining in this issue: the original ~11s idle staircase fingerprint (GC-class, likely the same mechanism at desk-idle churn rates — worth a re-measure on `43609a9` before chasing further).

### nikola-j — 2026-09-18

## Re-measured on glass (P4, 2026-09-19) — the staircase is gone from the native Lua tier and alive on the p8 tier

The tail this issue was left on was "re-measure the ~11s idle fingerprint on `43609a9` before chasing further". Done, two carts, hands-off, `player.tick` wrapped for per-frame `gc.mem_free()` deltas (never `mem_alloc` — the split-heap trap recorded above).

| cart | frames | churn/frame | collects | per collect |
|---|---|---|---|---|
| Brick Siege Lua (native Lua) | 2661 over 150s | **751 B** | **1** | 174 ms, 3.00 MB freed |
| dank tomb (PICO-8 port) | 2661 over 150s | **7,571 B** | **35** | first 205 ms / 2.78 MB, then **~45 ms / 523 KB** |

**The native Lua tier is fixed.** One collect per 2228 frames ≈ one per ~43 s, and a 150 s PERF capture of Brick Siege Lua shows `render=` **flat at 3 ms across all 76 samples** — no spike, no decay ramp. The staircase readout this issue was named for does not appear.

**The p8 tier still has it, in a different shape.** dank tomb churns **10x** what the native cart does and collects every ~76 frames — about one every 4.3 s, which is MORE often than the ~11 s this issue reported, but each one now costs **~45 ms instead of 160–200 ms**. At its 30 Hz logic a 45 ms frame is still a dropped tick, so it is felt.

The 523,376-byte constant freed by every steady-state collect is the new fingerprint, the way 18,256 was the old one: churn 7,571 B/frame x ~70 frames ≈ 530 KB, i.e. the arena fills and sweeps on a fixed cycle. The first collect of a run is the odd one (205 ms, 2.78 MB) — that is the big initial arena, not the steady cycle.

## What that re-aims this issue at

`43609a9` killed the **marshaller's** 11 KB/frame (every integer arg boxed as an mpz). What is left is not the bridge — Brick Siege Lua proves the bridge is clean at 751 B/frame. The remaining 7.5 KB/frame is specific to carts that run through the **p8 shim**, which is where the next attribution pass belongs: point `tools/p4_alloc.py` at a dank tomb frame the way session 3 pointed it at celeste, and name the allocation.

Worth knowing for whoever takes it: celeste itself is not in this tree's roster, so it was not re-measured; dank tomb is the closest available profile (same shim, same 1,348-line stdlib) and is also #217's worked example, so its frame budget is already characterised.

Probe method, for repeatability: attach, `py ws.exit()`, `run <title>`, wrap `ws.player.tick` to record `ticks_us` and the `mem_free` delta per frame, soak, dump. A positive delta is a collect; the negative deltas summed give churn.

### nikola-j — 2026-09-19

## Named and FIXED (2026-09-20, P4 on glass): the residual is the CART VM's collector, and the "MP churn" this issue was chasing was a split-heap reading of it

`tools/p4_alloc.py` pointed at a dank tomb frame the way session 3 pointed it at celeste finds **no MicroPython churn to name**. Per loop frame `gc.mem_alloc()` moves **688 B** — the same order as Brick Siege Lua's 751 — and across a 90 s soak MicroPython does not collect once.

### The measurement the last pass made, and why it read a different heap

`gc.mem_free()` is `free + max_new_split`, and `max_new_split` is whatever `heap_caps` has left. moycore's Lua small-object pool takes and returns **8 KB PSRAM chunks out of exactly that pool**, so on a Lua cart a `mem_free` delta is the CART VM's allocator, not MicroPython's. Sampling both counters plus `moycore.alloc_stats()` across every spike settles it — 24 consecutive spikes, all the same shape:

```
   46.3 ms  d_mem_free    -688  d_mem_alloc +688 | pool_cap 879552->618944  chunks 108->76  lua heap 953KB->495KB
   46.6 ms  d_mem_free -524976  d_mem_alloc +688 | pool_cap 871408->602656  chunks 107->74  lua heap 945KB->486KB
   46.6 ms  d_mem_free +523600  d_mem_alloc +688 | pool_cap 895840->586368  chunks 110->72  lua heap 956KB->494KB
```

`mem_alloc` never falls: **MicroPython never collects.** What happens on the 45 ms frame is the cart's Lua heap halving (~950 KB → ~490 KB) and the pool handing ~34 chunks back. So the **523,376-byte "steady-state collect" fingerprint was `max_new_split` moving with those chunks**, and "7,571 B/frame of p8-shim churn" was the same chunk traffic divided by the frames between two of them. The bridge really is clean; nothing on the shim tier needed shrinking.

### Why a whole collection cycle lands inside one frame

Lua's default INCREMENTAL collector is not incremental at a frame's scale. `incstep` paces itself against the **allocation rate**: per `2^gcstepsize` bytes the cart allocates it performs `(2^gcstepsize / sizeof(TValue)) * stepmul` work units — about a hundred bytes of traversal per byte allocated at the default `stepmul` of 100. So once `pause` starts a cycle it walks a ~950 KB heap several times over within one frame's worth of churn, and the cart pays the entire cycle as one stop-the-world pause. `gcstepsize` cannot divide that: it sets how OFTEN a step runs, never how much of the cycle is left to do.

That prediction is testable, and the A/B is the negative control:

| arm (60 s soak, fresh boot straight to the cart) | frames | frames > 35 ms | worst frame | Lua heap min/max |
|---|---|---|---|---|
| as shipped — Lua's incremental default | 3017 | **62** (1 per 49) | 44.4 ms | 484 / 959 KB |
| `luagc inc 200 100 10` (4x finer steps) | 2738 | 62 | 45.7 ms | 484 / 959 KB |
| `luagc inc 200 100 8` (32x finer steps) | 3028 | 60 | 47.2 ms | 490 / 964 KB |
| **`luagc gen`** | 3012 | **0** | **26.4 ms** | 487 / **578** KB |
| `luagc gen` + majormul 50 | 3005 | 0 | 26.5 ms | 487 / 575 KB |
| `luagc gen` + majormul 75 | 3070 | 0 | 26.3 ms | 487 / 575 KB |

Step size moves nothing, exactly as the model says. Generational removes the class: a minor collection traverses only what was allocated since the last one, which is a frame's worth by construction. The Lua heap peak also falls by a third, so this is not a pause/memory trade — the collector simply stops letting garbage pile up to a cycle's worth.

### The fix

`load()` puts every run on the generational collector, after its settling collect and before any `luagc`-armed override, so `luagc inc` still puts a run back on Lua's own schedule for an A/B. One line in `native/moycore/modmoycore.c`, so it reaches both P4s, both S3s and the browser head together.

**After, on the flashed image (P4, dank tomb, 150 s, fresh boot straight to the cart):**

| | before (same image, `luagc inc`) | after (as shipped) |
|---|---|---|
| frames > 35 ms | 152 (1 per 46) | **1** |
| time in those frames | 6549 ms | **204 ms** |
| mean frame | 14.00 ms | 14.29 ms |
| Lua heap min/max | 483 / 958 KB | 487 / **578** KB |
| cart logic | 9092 ticks | 9098 ticks — a flat 60 Hz either way |

The single frame left over 35 ms is the SAME one in both arms — one ~200 ms frame per run, 202.0 ms with the collector incremental and 203.6 ms with it generational — so it is not this mechanism at all. It has the signature of the first-collect outlier this issue already recorded (205 ms, 2.78 MB): MicroPython sweeping the boot arena once, early in the run. Once per launch, and it belongs to the heap #66 tracks rather than to a staircase.

The 0.3 ms of mean frame is what the generational write barrier costs, against 6.3 s of pauses it removes from 150 s.

**And it is not only dank tomb.** `moss moss` — the cart whose parse burst is why `load()` collects at all — on the same image, same 60 s shape:

| moss moss | before (`luagc inc`) | after (as shipped) |
|---|---|---|
| frames in 60 s | 2185 | **3310** |
| mean frame | 18.69 ms | **11.51 ms** |
| frames > 35 ms | 10 (1 per 219) | **0** |
| worst frame | 56.3 ms | **29.1 ms** |
| Lua heap min/max | 1047 / **2010** KB | 1040 / **1209** KB |

That settles the memory question the other way round from the way it was worth asking: on a cart with a megabyte live set, `pause=200` lets the incremental collector sit on a second megabyte of garbage before it starts, and the generational one never does. 800 KB of PSRAM back on the board where "not enough memory" is a real failure.

### Also landed

- `tests/test_moycore_pool.py` grew the guard: a cart with a big live set and a modest per-tick churn, asserting both that a run reaches the generational collector and that no single tick reclaims a third of the heap. Forced back onto the incremental schedule the same scenario reads `(peak 1351 KB, worst single-tick drop 667 KB, 9 of 600 ticks collecting)` against generational's `(812, 126, 44)`, so the guard fails the way it is supposed to.
- Its churn-cycle test now watches 24 rounds instead of 6: generational promotes the survivors of a burst it catches mid-fill, so that pool swings to about twice its resting size on the odd round and drops straight back — a return, which six rounds is too narrow a window to tell from a ratchet.
- `tools/p4_alloc.py`'s DEAD ENDS carries the `mem_free`-is-not-MicroPython trap, which is the one that cost this issue a session.

**Closing it.** Both causes are named and fixed — `43609a9` for the marshaller, this for the collector — and no periodic spike survives a 150 s soak of the cart that had one every second. The per-board verdict is the P4's only: no S3 was attached this session, and `luagc` is how the same A/B is run there.

### nikola-j — 2026-09-20

## The generational default confirmed on the S3 (T-Deck, 2026-09-20) — same direction, smaller, and it does not hurt

This fix shipped to every board on P4 evidence alone, and the standing rule is that per-board verdicts do not transfer. So it was A/B'd on the second silicon tier before being left there.

T-Deck flashed from `dev` (`4be6cd4` + `b856724`), dank tomb pushed to its SD, hands-off, `ws.player.tick` wrapped for per-frame `ticks_us`. Two **alternating** rounds of 90 s per arm — `luagc inc` puts the run back on Lua's own schedule, `luagc gen` is what ships — with the probe armed 15 s after `run` so the parse burst is behind it.

| dank tomb, 90 s/arm | `luagc inc` | as shipped (gen) |
|---|---|---|
| p99 frame | 82 / 79 ms | **52 / 52 ms** |
| top-5 frames | 84, 84, 84, 93 / 84, 84, 84, 86 | **53, 53, 54, 55 / 54, 54, 55, 60** |
| VM heap | 682 / 715 KB | **554 / 508 KB** |
| mean frame | 43.6 ms | 43.5 ms |
| p50 | 43 ms | 43 ms |

**The tail is the signal and it reproduces in both rounds:** the incremental arm carries a cluster of ~84 ms frames that the generational arm does not have at all, and p99 drops 79–82 → 52 ms. Heap is ~25 % lower, the same direction as the P4. Nothing regressed.

**Mean frame is unchanged, and that is expected rather than a null result.** dank tomb runs at ~43 ms/frame on this board — 23 fps of a declared 60 — so it is compute-bound here and collection is a minority of the frame. On the P4 the same cart holds its 60 Hz tick, which is why a collection pause there *is* the whole visible defect. Same mechanism, different share of the budget.

**Two things that would mislead the next reader of this data:**

- **A ~300 ms frame appears in 3 of the 4 arms, in BOTH modes** (inc 330/288, gen 324/69). It is not this mechanism — it is the once-per-run MicroPython boot-arena collect already noted above. A single round is not enough to see that: the first A/B run here happened to miss it in the inc arm and read as "87 → 321 ms, generational is worse", which is the opposite of what four arms say.
- **Mean and p50 are not controlled metrics for this cart.** One inc arm read 26.5 ms/2669 frames against 43.6/1749 in the other — a hands-off game wanders into different scenes, and the workload goes with it. p99, the top-5 cluster and the heap are what survive that.

No Guition S3 was measured; it is the same silicon as the T-Deck and the switch is `luagc inc`/`gen` if anyone wants the third point.
