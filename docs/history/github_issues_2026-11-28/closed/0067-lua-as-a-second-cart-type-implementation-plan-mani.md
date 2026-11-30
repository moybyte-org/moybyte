# #67 — Lua as a second cart type: implementation plan (manifest runtime seam)

- **State:** CLOSED
- **Labels:** area:carts, status:pending-testing, maturity:device, build:device
- **Author:** nikola-j
- **Created:** 2026-07-04
- **Updated:** 2026-09-10
- **Closed:** 2026-08-02
- **URL:** https://github.com/moybyte-org/moybyte/issues/67

## Description

Implementation issue for the dual-runtime plan. **Evidence thread: #6** (all hardware-measured on the XIAO S3 perf lab, 2026-07-03/04): Lua 5.4 runs sakura's logic **5.0x faster** than MicroPython (2.69ms vs 13.5ms); a **fully bridged cart** — physics + 120 `spr()` through the exact `[next,colorkey,scale,token,(tile,x,y,flip)*N]` batch array — runs **3.73ms/frame** (`experiments/lua_bridge/`, checksum-verified); total cart footprint **41.1KB** flat; GC ~24µs/frame incremental, **0.379ms worst full collect** (vs the console's 66–143ms MicroPython collects).

**Architecture (settled by the spike):** the console stays MicroPython — Lua is only ever a *cart* runtime, selected per cart by `manifest.json` `"runtime": "lua"` (the seam the v0.5 plan reserved). The engine core — compositor, flush, batch protocol, web view, OTA, cart store — needs **zero** changes; the batch queue is proven VM-neutral in practice.

## Phase 1 — `moy_lua` native module + build glue (the risk lives here)
- [ ] Vendor Lua 5.4.7 as a staged component in `build.sh` (sources ready in `experiments/lua_bridge/components/lua`; ~150–200KB flash, fits the 4MB slot)
- [ ] `native/moy_lua/modmoy_lua.c`: one `lua_State` per running cart — `load(src)` / `call("_update", dt)` / `call("_draw")` / `error()` / `close()` / `mem_kb()`; custom `lua_Alloc` into PSRAM (41KB budget measured); safe stdlib only (base/math/string/table — no io/os)
- [ ] **Two-tier API registration:** hot ops (`spr`, `cls`) write the batch array directly in C (the bridge-spike code, hardware-proven — fix the flagged deviation: camera applies at `blit_batch` time, NOT at append time); everything else (`line`/`rect*`/`circ*`/`print`/`map`/`camera`/`clip`/`pal`/`btn`/`btnp`/`sfx`/`pmem`) is a C trampoline invoking the existing Python `make_api` closure via `mp_call_function_n_kw` — 100% semantic parity, zero logic duplication, dispatch cost identical to what Python carts pay today
- [ ] Milestone: headless `sakura.lua` running on the T-Deck at the bridged frame rate

## Phase 2 — console launch seam
- [ ] `moy_carts`: pass the manifest `runtime` field through (pure fs, trivial); cart folder carries `main.lua`
- [ ] `Workstation` launch path: `runtime == "lua"` → a proxy whose `_update`/`_draw` call `moy_lua`, instead of `exec(main.py)`; `lua_pcall` errors route into the existing cart-error screen; `close()` on exit (cart OOM kills its own state, never the console)
- [ ] `pmem`/save via the bridged store callable (same `pmem.json`, same #47 versioning/preservation)

## Phase 3 — host parity
- [ ] `runtime/` lupa-backed runner: register the host `make_api` dict as Lua globals (lupa makes Python callables directly callable), same `runtime` branch in `build_workstation`; optional dependency, feature-gated
- [ ] Web console / web view: verify zero work needed (records at canvas level)

## Phase 4 — conformance
- [ ] One built-in Lua cart (sakura port) as the living proof; bump-versioned like every built-in (#47)
- [ ] Golden-frame parity test: the same scene as a Python cart and a Lua cart must be pixel-identical (the #63 `_PyGate` protocol-test pattern transfers)
- [ ] Protocol tests for the C-side `spr` twin (array shape, clamps, run breaks)

## Phase 5 — UX tail
- [ ] Keyboard: per-language symbol palette — the T-Deck has **no `=` key** and Lua leans on `=` `~=` `..` (the palette mechanism exists, built for Python's missing chars)
- [ ] Lua traceback → the kid-friendly error line display (adapt the Python parser)
- [ ] `docs/moy_cart_api.md`: Lua column (same calls, same args — `spr(1, x, y)` is valid in both languages by design)
- [ ] NON-goal for v1: blocks compiler emitting Lua (stays Python-only)

## Sizing & order
~6–9 focused sessions, built in phase order — Phase 1's on-device stability (MP↔Lua lifecycle) is the only real unknown left; everything else is measured or mechanical.

## Trigger + outcome (2026-06-26 decision, sharpened 2026-07-04 by owner)
**Python-first stands until we are CERTAIN MicroPython is really too slow** — a cart class that matters still missing its frame-rate bar *after the engine-side levers are spent* (the #66 ledger tracks them: spr_gate, cache geometry, SRAM-bounce flush + GDMA layer copy, native text #62 / map #32, dirty-rect). Feasibility being proven (#6) is explicitly NOT the trigger, and neither is Lua being 5x faster in isolation — the certainty must be measured, on-hardware, levers exhausted.

**If that certainty arrives, the roles FLIP — this is not "add Lua alongside":**
- **Lua becomes the PRIMARY cart language** (default for new carts; docs/examples teach it first).
- **MicroPython becomes the SECONDARY cart runtime**, kept for what it's uniquely good at: carts where speed doesn't matter, and hardware/electronics carts (`machine`/GPIO/I2C — MicroPython's ecosystem, which Lua simply doesn't have). The console itself stays MicroPython either way.

The implementation phases above are identical under both framings — the manifest `runtime` seam is symmetric, so which language is "default" is a docs/templates choice, not an architecture one.

Secondary trigger, independent of speed: **PICO-8/TIC-80 cart importing** (`docs/porting_pico8.md`, #11), where Lua *source compatibility* is the whole point.

Related: #6 (evidence), #11 (TIC-80-shaped API), #66 (perf ledger), #22 (web).

## Comments (16)

### nikola-j — 2026-07-04

Trigger-gate note (2026-07-04): the #66 REPR_C fix materially strengthens MicroPython's case — sakura logic is now ~11ms/frame (was 13.5ms *bare* on the reference board pre-levers) and the GC-pause objection is gone (92x churn reduction, collects ~5min apart). The honest speed comparison is now roughly Lua 2.7ms vs MicroPython ~11ms on the same workload (~4x, down from the headline 5x, with MicroPython's worst pauses no longer user-visible). Per the sharpened trigger above, we are FURTHER from 'certain mpy is really too slow' than when this issue was filed — the PICO-8/TIC-80 import trigger is now the more likely path in.

### nikola-j — 2026-07-07

## Trigger evaluation: the parking criterion has (provisionally) FIRED — evidence from the 2026-07-07 owner flash

This issue was parked behind the sharpened trigger (ledger #66): *"mpy really too slow / GC pauses we can't fix engine-side."* The REPR_C fix cleared the float-boxing metronome, which moved the trigger away. Tonight's owner serial (the fast-by-default batch flash) shows the second, slower metronome is still there and is structural:

- `GC collect=94ms / 114ms / 117ms / 140ms / 145ms / 150ms` — roughly one stop-the-world collect every 30–70s of play, on every cart (Battle City, Sky Run, Tap Only Red, Hop Quest, Letter Blitz sessions all show them), live≈480–630k, churn 330k–1.1MB per window.
- This is the **object-churn** metronome (lists/strings/tuples from ordinary kid code), not floats. Allocation diets (#72, the in-place idioms) only stretch the CADENCE; the per-collect COST is live-set + heap-scan bound and stop-the-world. **Stock MicroPython has no incremental GC** — the class cannot be fixed engine-side, only shaved:
  - shrink the gc heap (big buffers already moved to moy_alloc) → sweep cost down, maybe 120→~50ms — still a felt hitch at 30fps;
  - collect at natural pauses (cart open/exit) → helps, can't prevent in-play collects.
- **Lua 5.4's GC is incremental** — collection amortizes into sub-ms steps per frame; the pause class does not exist. The #6 spike already proved the bridge on hardware: a full sakura frame through the REAL native batch protocol from Lua in 3.73ms.

**Caveat before calling it fired for good:** tonight's session ran PERF DIAG ON, which adds its own hitches (the 30s forced collect + 20s SD flush dominate the HITCH lines). The confirmation step is one PERF-DIAG-OFF play session: the implicit `GC collect` lines will still fire (they're churn-driven, not diag-driven) — if the ~minute metronome is still FELT there, the trigger is confirmed and the Phase-1 bridge (this issue's plan) should start.

Also for honesty: two of tonight's "stutter" impressions have other owners — Tap Only Red's feel is likely #74 (GT911 stalls delay tap registration; 13% of touch reads >20ms this session), and Sky Run was wrongly capped at 30fps by the manifest-fps pipeline bug (fixed, commit 2078333).

### nikola-j — 2026-07-07

## Spike RESULT: auto-native carts — built, integrated, pixel-proven (commit 208f71a)

Before committing to the Lua bridge, we ran the cheap alternative: **the loader now compiles kid Python to machine code** via MicroPython's own native emitter. `Player.start` rewrites the cart source (`@micropython.native` above every top-level def — detection probes the emitter by compiling, since the decorator is a compiler construct invisible at runtime), with two guardrails: emitter-refused carts fall back to pristine bytecode automatically, and crash lines are mapped back through the inserted decorator offsets so #24's drop-on-the-bad-line stays exact. Host CPython stays bytecode (auto-off).

**Measured (unix MP, integrated path):** sakura `_update` 183.8 → 152.1µs (**−17%**), letter_blitz draw −8%, all five A/B'd seed carts **byte-identical pixel digests** over 400 deterministic frames. The S3 delta should be **larger** — its per-call dispatch cost dominates kid loops (CALIB: `call4=6447us/100` ≈ 64µs per call) and that's precisely what the emitter eliminates. The next flash carries it; the PERF `logic=` column tells the story (sakura expected well under its 15–19ms).

**Watch item:** native code is ~3× bytecode size in the gc heap → bigger live set → marginally longer GC collects. If `GC collect=` worsens, the revert is one line (`NATIVE_CARTS = False`).

**Relation to the Lua decision:** complementary, not a substitute. Auto-native attacks the *speed* half of the interpreter tax (dispatch/call cost) for free; it does **nothing** for the GC-pause metronome — the collects are still stop-the-world and churn-driven. So the trigger question stays what it was: if the diag-off session still shows the felt ~minute metronome, Lua remains the paradigm fix, now with auto-native carrying the speed side in the meantime.

### nikola-j — 2026-07-07

Trigger resolution (2026-07-08, owner feel test on the governor-off build): **"without the diag knob there is no stutter"** — the felt-stutter trigger for Lua does NOT fire. The metronome was PERF DIAG's own forced collect + SD flush (#68, now separately gated), and the #66 live-set diet cut organic collects to 62–110ms every few minutes.

So Lua's status moves from firefight to **strategic tier upgrade**, with a crisp value proposition the auto-native spike sharpened: the native emitter erased call dispatch (Battle City logic halved) but CANNOT touch arithmetic-dense float loops (Sakura's 13–16ms unchanged) — exactly the class the #6 spike ran at 3.73ms/frame from Lua. Lua buys: the logic-bound cart class (~4x), the GC-pause class (incremental GC, separate heap), and headroom for the 60fps tier. The architecture notes (Lua-in-MPy coexistence: separate heap_caps heap, GIL release around tick, lua_gc(GCSTEP) per frame, pump pokes from the bridge) are in this thread. Decision is product priority now — no engine blocker either way. Frame-path context: #66 body.

### nikola-j — 2026-07-12

Auto-native constraint found + fixed (#66's repeat-run cliff): the esp32 exec arena (esp_native_code_commit) is GROW-ONLY — per-PLAY recompiles exhausted it in ~5 heavy-cart compiles, silently falling back to bytecode at half speed. Shipped: compiled-code cache per source version + esp32_native_code_free.patch (arena reclaim on compile miss, bound via moy_gfx.native_code_free_all). Owner-verified: native=1 through 17 runs incl. edits. Follow-up for the P4: apply the twin patch in its build.sh (the weak-symbol binding no-ops there today, cache-only).

### nikola-j — 2026-07-14

## Phase 1 SHIPPED + ON-GLASS (2026-07-14, P4 first): the A/B verdict is in — logic 6–7ms/spikes-to-24 (Python) vs a flat 4ms (Lua), same cart, same board

**What landed today (working tree, spans Phases 1–3):**
- **Phase 2** (the launch seam): manifest `runtime`/`main` passthrough through load/save/duplicate/seed + `carts_data` codegen; `Player._start_lua` (same make_api ns, error panel on missing runtime / load / mid-frame errors, `close()` on exit via `release_world`); journal entries name the cart's real main file.
- **Phase 3** (host): `runtime/lua_host.py` (lupa, Lua 5.4 pinned, sandboxed to base/math/string/table, `python` bridge removed), injected by `build_workstation` when lupa imports. Web view verified zero-work (records at canvas level, owner-confirmed in the browser).
- **Phase 1** (the device runtime): `native/moy_lua` — vendored Lua 5.4 (safe-stdlib subset only, unused libs excluded from the build), one VM per run with a **PSRAM `lua_Alloc`** (the cart's whole Lua heap lives outside the MP gc heap; `close()` frees it wholesale — no fragmentation residue), nlr-protected generic trampoline (tuple returns fan out to Lua multivalues, so `touch()` needs no wrapper), and the **hot C `spr`** appending int16 quads straight into `DeviceCanvas._batch_arr` with the exact spr_gate protocol (own token `0x7A11`, `begin_batch` upcall on run breaks). Layers/images stay Python-side behind int-handle glue (`device_api.LuaCartRun`, staged to BOTH boards). The web-view TeeCanvas declines the fast path (its `__getattr__` would have handed the C spr a recorder bypass — same trap `make_spr_gate` shadows against).
- **The instrument cart**: `system_carts/sakura_lua.moy` — a line-faithful Lua twin of sakura, bit-identical to the Python original over 600 frames / 72,600 draw events (host parity harness + golden test, `tests/test_lua_sakura_parity.py`).

**On-glass, P4 (owner session, PERF DIAG on, windowed desktop, same scene):**

| | fps | logic | spikes |
|---|---|---|---|
| Sakura (Python, auto-native) | 35–40 | 6–7ms | **19–24ms every few samples** (the alloc-churn GC class) |
| **Sakura Lua** | **50** | **4ms — identical on every sample** | **none** (0 HITCH lines, ~90s total) |

The spike class the whole Lua case rests on is simply **absent** — incremental GC + separate heap doing exactly what the #6 spike predicted, now in the full console with the real API. VM survives window-over-game, repeat runs, and exit teardown.

**Costs:** ~230KB flash per board (T-Deck app image now 4.04MB — ~156KB under the 4MB OTA slot, watch it); bridged cart footprint per the spike ~41KB PSRAM.

**Remaining:** T-Deck on-glass verify (image built + module linked, needs the USB flash dance); Phase 4 protocol tests for the C spr twin; Phase 5 UX tail (Lua traceback → crash line, `=`/`~=` symbol palette, docs column). The roles-flip (Lua-primary vs Python-primary) stays the product decision — but the certainty trigger this issue was parked on now has its measured answer.

### nikola-j — 2026-07-14

## T-Deck on-glass (2026-07-14 evening): first build was 2x SLOWER than Python — two S3-specific taxes found + fixed, now at parity

**The regression (owner-measured):** Sakura Lua logic **10–11.5ms** / render 5.4 / 36–39fps vs Python Sakura's 5.5–5.9 / 2.7 / 48–50 on the same board — despite the #6 spike running the same physics at 2.69ms on the same silicon. The bridge protocol was healthy (BATCH: 1 flush / 120-sprite run, `batch=0.96ms`, identical to Python); the VM itself was slow.

**The two taxes (both spike-vs-module deltas, both S3-only — the P4 never showed either):**
1. **`-Os`.** The MicroPython esp32 port compiles usermod sources at `-Os`; the spike's component built Lua at `-O2`. Fixed with in-source `#pragma GCC optimize("O2")` in every vendored `lua/*.c` — the #77 moy_gfx lesson verbatim (cmake source-file properties never reach the linked objects; and the same pragma that was null on the P4 is decisive on the compute-bound S3).
2. **All-PSRAM `lua_Alloc`.** The module forced the whole Lua heap into `MALLOC_CAP_SPIRAM`; the spike's VM lived in internal SRAM. The hot working set (Lua stack, the petals' TValue arrays) behind the S3's 120MHz-OCT PSRAM cache is latency-bound. Now: **internal-SRAM-first with a 48KB headroom floor** (WiFi/DMA pools never starve) and PSRAM fallback so a big cart still loads.

**After (owner-verified):** Sakura Lua **50–51fps, logic 5.1–6.0ms, render 2.7–3.0ms**, zero SLOWLOGIC — parity-to-slightly-ahead of Python-with-auto-native on the S3, and the T-Deck app image *shrank* 72KB (3.97MB, ~228KB OTA headroom).

**Cross-board summary (both owner-measured, same cart, same scene):**

| | S3 Python | S3 Lua | P4 Python | P4 Lua |
|---|---|---|---|---|
| fps | 48–50 | **50–51** | 35–40 | **50** |
| logic | 5.5–5.9ms | 5.1–6.0ms | 6–7ms | **4ms flat** |
| GC spikes | (periodic collects) | none seen | **19–24ms** | none |

**Open levers recorded, not taken:**
- **`LUA_32BITS`** — Lua 5.4 defaults to 64-bit doubles = soft-float on both boards' single-precision FPUs; 32-bit floats would use the HW FPU + halve TValue size (better cache). Would likely put the S3 Lua number clearly ahead. Costs: numeric semantics diverge from the host runner's doubles (host golden-parity stays host-only either way) + int32 ceilings. Decide at Phase 5.
- **Trampoline garbage diet** — a Lua run grows the MP heap ~170B/frame (e.g. `cfg("breeze", 18)` allocates a fresh MP string per call); mopped by normal GC cadence, worth interning later.

### nikola-j — 2026-07-14

**Landed on master as `4db0f9c`** (docs `9735d42`). Final P4 re-verify on the `-O2`/SRAM-first build (scripted serial, 2026-07-14 evening): Sakura Lua **50–51fps, logic 3–4ms** (was flat 4 on the first build) — both boards now run the O2 module. Cross-board state: S3 parity-to-ahead vs auto-native Python, P4 decisively ahead with the GC-spike class absent. Remaining on this ladder: Phase 4 protocol tests for the C spr twin, Phase 5 UX tail (crash-line mapping, symbol palette, docs column), and the LUA_32BITS decision.

### nikola-j — 2026-07-16

## Phase 4 + Phase 5 tail: landed on master as `21c1278` (2026-07-15) — independently re-verified 2026-07-16

A verification pass today (line-by-line against the plan, not the commit message) confirms the whole host-workable tail from the 2026-07-14 "Remaining" list is on master:

- **Phase 4 — C `spr` twin protocol tests** (`tests/test_device_canvas_parity.py`): `_LuaSpr`, a line-for-line Python transcription of `modmoy_lua.c`'s `l_spr`, pinned against the Python `spr_tile` path for pixel parity, exact int16 array shape/header/clamps/truncation, run-break + coalescing counts (incl. 512-quad overflow and Lua↔Python cross-writer interleave via the two tokens), and bad-arg errors never silently falling back. `tests/test_micropython_spike.py` greps the vendored C for the hardware-learned invariants (SRAM-first `lua_Alloc` + 48KB floor, in-source `-O2` pragmas, token `0x7A11`, sandbox strip) so drift fails a test.
- **Phase 5 — crash lines**: `runtime/player.py` `_lua_err_text`/`_lua_cart_line` parse `cart:N:` / `[string "cart"]:N:` (both backends load the chunk as `@cart`), shared + MicroPython-safe (no regex), used from `_start_lua` and the mid-run tick path; representative error shapes pinned in `tests/test_lua_cart_launch.py`.
- **Phase 5 — per-language symbol palette**: `runtime/code_layer.py` swaps Python's unused `;` cell for `~` when `manifest["runtime"] == "lua"` (same cell count, layout untouched); `~=`/`..` are two adjacent taps — a deliberate simplification over multi-char-insert plumbing. Highlighter branches per-language (`--` comments, Lua keywords), memoized.
- **Phase 5 — docs**: `docs/moy_cart_api.md` "Writing a cart in Lua" section (manifest fields, full Lua twin of the example cart, multivalue `touch()`, colon-call layers, sandboxed stdlib, `sakura_lua.moy` reference, lupa-optional host note).

Full suite on this checkout: **1244 passed, 10 skipped** (skips = the lupa-optional guards + unrelated pyflakes/websockets/celeste skips).

**Remaining on this issue:** only the **`LUA_32BITS` decision** (and the standing non-goal: blocks compiler emitting Lua). Everything else on the phase ladder is shipped and on-glass on both boards.

### nikola-j — 2026-07-18

**Owner decision (2026-07-18): dual-track — both runtimes stay first-class.** No roles-flip, no demotion. The language pick is framed by what the kid wants to learn, not easy-vs-fast internals:

- **Python** — "you want to learn programming / hardware integration" (blocks graduate into it; `machine`/GPIO-style hardware carts stay Python territory).
- **Lua** — "you want to learn game development" (the perf tier: ~4ms flat logic, no GC spikes, measured both boards).

What this implies:
- ＋New in the project picker offers the track choice (two framings, not "Python vs Lua" jargon); seed templates for both.
- Docs teach both side by side (`docs/moy_cart_api.md` already has the Lua section) — neither is "the" language.

**Automated conversion (owner asked whether constricting the API enables it — assessment):**
- **Blocks carts: essentially free and 100% faithful.** Teach the blocks compiler to emit Lua as a second target alongside Python; a blocks cart can then flip runtime any time. This is the highest-value, lowest-risk piece — do it first.
- **Hand-written Python → Lua: feasible as a constrained-subset transpiler** (ast → Lua source). The cart API already maps 1:1 (the sakura ↔ sakura_lua parity harness proves it line-for-line). The work is in language semantics, not the API: 0- vs 1-based indexing, `append`→`table.insert`, `range`→numeric `for`, floor-division/modulo on negatives; forbid classes/comprehensions/slicing in the convertible subset (a lint gate in the spirit of `check-portable`). Ship it as **"convert with a report"** — flag the lines it couldn't translate — never a silent pass.

**Still open: `LUA_32BITS`.** Note this decision *leans against* it: cross-runtime and host↔device numeric parity gets more valuable once kids move carts between languages, so keep 64-bit doubles unless a measured S3 win forces the trade.

### nikola-j — 2026-07-18

**Owner decision (2026-07-18): `LUA_32BITS` = ON.** "We aren't making scientific software here" — the HW-FPU floats + halved TValue win the trade; the int32 ceiling and ~7-digit floats are fine at kid-game scale. (Device MicroPython already runs ~30-bit REPR_C floats, so 32-bit Lua actually *matches* device Python's numerics more closely than doubles did.)

Landed in the tree (uncommitted, needs a CI build + on-glass verify — no C builds on the dev box):
- `native/moy_lua/lua/luaconf.h`: `#define LUA_32BITS 1` with a marker comment (one edit covers both boards — the P4 stages the same vendored tree).
- `tests/test_micropython_spike.py`: invariant 7 pins the flag so a re-vendor can't silently lose it.
- `docs/moy_cart_api.md` Lua section: a "numbers on the device are 32-bit" note (wrap at ±2.1B, ~7-digit floats, sim-vs-device drift caveat).

Accepted consequences, recorded: host lupa stays on 64-bit doubles, so golden-frame parity (the sakura_lua A/B) is **host-only** for float-heavy carts; device integers wrap at 2^31.

**On-glass verify checklist:** sakura_lua boots + plays right on both boards; S3 logic-ms delta vs the doubles build (the whole point — expect the soft-float tax gone); pmem round-trip of a large int. With this, every decision on this issue is made — closes after the on-device pass.

### nikola-j — 2026-07-18

**LUA_32BITS builds are green on CI (2026-07-18).** Ready for the on-glass verify pass:
- **T-Deck (S3):** run [29663844361](https://github.com/nikola-j/moybyte/actions/runs/29663844361) → artifact `moybyte-firmware-tdeck` (built from `2afb716`).
- **P4:** run [29664922531](https://github.com/nikola-j/moybyte/actions/runs/29664922531) → artifact `moybyte-firmware-p4` (built from `87cf17f`; same Lua flag, plus CI-only fixes in between).

The P4 CI leg needed two unrelated infra fixes along the way, now on master: `build.sh` self-heals a missing `~/.espressif` (evicted cache) by probing for `idf.py` and running `install.sh` (`9c9704a` + `19c7397` — note esp-idf v5.5.1's `export.sh` ends in an unconditional `return 0`, so its exit status is meaningless), and the workflow's collect step now also scans the repo-root `dist/` where the P4 image lands (`87cf17f`).

### nikola-j — 2026-08-02

## Closing — `LUA_32BITS` verified on glass (owner, 2026-08-02)

The last item on this ladder was the on-device pass for the `LUA_32BITS` decision (made 2026-07-18, landed `6ddaf7c`, CI-green builds the same day, verify outstanding since). **Owner confirms Lua carts run correctly on hardware.**

That closes the phase ladder end to end:

- Phase 1-3 (native module, launch seam, host parity) — on glass both boards 2026-07-14 (`4db0f9c`)
- Phase 4-5 (protocol tests, crash-line mapping, symbol palette, docs) — `21c1278`, re-verified 2026-07-16
- `LUA_32BITS` — decided ON 2026-07-18, now verified on glass

**Recorded honestly, two checklist items were not individually measured:** the S3 logic-ms delta versus the doubles build (the soft-float-tax number that motivated the flag), and a `pmem` round-trip of an int past the 2^31 wrap. Neither gates the close — the flag is in the shipped image and carts behave — but neither is a number we have. If the S3 delta ever matters it can be A/B'd from the ledger side (#66); the int32 ceiling stays an accepted consequence, documented in `docs/moy_cart_api.md`.

Standing non-goals unchanged: the blocks compiler emitting Lua stays out of scope here (recorded as the highest-value follow-up in the 2026-07-18 dual-track comment), as does the constrained-subset Python→Lua transpiler.

### nikola-j — 2026-09-09

## 2026-09-09 — the Lua frame opens per verb, and it says the slow p8 ports are Lua-bound

The owner reported the heavier PICO-8 ports unplayable on the T-Deck. Every meter we had read zero on them (`DRAW2` all-zero, `BATCH` 0 sprites) because a Lua cart draws through moycore's own C verbs, not the instrumented `DeviceCanvas` ops — so "render = 50 ms" was an unopenable box, and three passes had ended at "the cart's own code".

**Shipped (dev `9f6af11`):** `moycore.profile(on)` / `verb_stats()` / `verb_reset()`, plus `verbs on|off|reset` on the dev channel and a per-frame `VERBS` line. It wraps each C-function global in a closure that calls the original directly (no Lua frame, `lua_upvalueindex(1)` still resolves) and **gates at install, not per call** — disarmed, a cart's globals ARE the vendored C functions. Clock is the CPU cycle counter, because `mp_hal_ticks_us` at 3000 calls a frame would have been the measurement. Cost with it off, in-level fixtures, diag off:

| cart | T-Deck | Guition S3 |
|---|---|---|
| pico off road | 19.5 → 21.5 | 21.5 → 22.5 |
| moss moss | 19.0 → 19.0 | 19.0 → 19.0 |
| dank tomb | 30 → 29 | 30 → 30 |
| low mem sky | 25 → 25 | 31 → 31 |

**A methodology note that changed a conclusion.** Charged inclusively, `foreach` reads as the slowest thing in moss moss — 5 calls a frame, 10 ms — and aims a fix at the wrong file, because all but ~1 ms is the Lua it was handed. Self and inclusive are both kept now, and `in=` prints only where they differ.

### Where the frames go (ms per frame, T-Deck / Guition)

- **moss moss** — tick 44-50 ms. Verbs 15.4, but 8.9 of that is Lua under `foreach`: **~6.5 ms is C, ~37-43 ms is the interpreter. 83% Lua.**
- **pico off road** — render 18-38, scene-dependent. `rectfill` 641 calls @ 6.4 µs = 4.13; `map` 2 calls @ 1.57 ms = 3.14 (256 tiles, one `moy_spr` each). Lua ~26/20.
- **low mem sky** — `spr` 409 @ 9.2 µs = 3.75; `pal` 421 @ 6.8 µs = 2.88; `palt` 1204 @ 1.16 µs = 1.40. Lua ~21/17.
- **dank tomb** — the only dispatch-shaped one: ~3500 calls a frame of `band`/`shr`/`bor`/`shl`/`peek`/`poke`/`lut_span` for ~5.3 ms, **~3.5 ms of it pure crossing.**

**The C call floor is ~1.0 µs, not the ~1.65 in `docs/perf_native_gap_v1.md`** (`flr` 1.03 over 680 calls a frame, `palt` 1.16 over 1204). The doc is corrected.

### No perf fix landed, and why

The verbs most out of line per call are p8's table-form `pal()` walking `lua_next` and the map walk at 6.1 µs a tile — both in `moy_p8.c`, which is VENDORED, as is the `p8_lua_port.py` shim that would fuse dank tomb's operators (and it already fuses one call per operator). And the arithmetic does not reach: deleting every crossing dank tomb makes saves 3.5 ms of the 5 it needs, and deleting every C verb call moss moss makes still leaves it over a 33 ms budget.

### Can they reach 30 fps

- **moss moss — no**, and no engine lever reaches it. Its tick IS the interpreter.
- **pico off road — already does in cheap scenes** (`fps=29/30 miss=6` T-Deck, `30/60 miss=0` Guition), not in expensive ones.
- **dank tomb / low mem sky — a product choice, now measured.** At the imported `_update60` they draw 25-29 while missing 48-59 of 120 ticks, i.e. **the game runs at ~45% speed**. Declaring `fps: 30` settles the scheduler at `tick=30/2 miss=0`: **full game speed at 15 drawn fps**. The scheduler probes div−1 and reverts, so 30 logic with 30 draws does not hold on either S3. Owner's call; unchanged pending it.

### nikola-j — 2026-09-09

## 2026-09-09 — the shim's share, measured per function (dev `2df527d`)

Following the C-verb profiler above, the interpreter half is now split too: a sampling hook (count hook every N VM instructions, `lua_getinfo` for source + linedefined) attributes Lua time per function, and the emitted shim is one contiguous block at the top of a cart's `main.lua`, so shim and cart separate on a line range. Sampling rather than call/return on purpose — a call hook charges per call and would inflate exactly the small, frequently-called shim functions under test; `tests/test_moycore_loop.py` pins that with a fixture built to a known 3:1 split, where the instrument reads 75% and a call-weighted one reads 50%.

### There is no general shim tax

| cart | shim / cart (T-Deck) | (Guition) | the shim's cost, where it exists |
|---|---|---|---|
| moss moss | **39% / 61%** | 39% / 61% | `split` 26.6% (230 calls a frame) + its inner `keep` 12.6% (460) |
| low mem sky | 14% / 86% | 13% / 87% | `srand` 7.1%, `rnd` 6.9% |
| dank tomb | 10% / 90% | 10% / 90% | `__p8_lut_span` 6.2%, `map` 3.1% |
| pico off road | **0% / 100%** | 0% / 100% | none — a software 3D renderer in cart Lua |

So it is 0–39% depending entirely on which stdlib verb a cart leans on, and where it is large it is ONE function.

**Perturbation, stated honestly:** moss moss runs 19–20 fps disarmed and 13.0 armed at intervals of 256, 1024 and 4096 alike. That flatness identifies the cost as Lua 5.4's per-instruction `luaG_traceexec` detour rather than the sampling, and the defensible claim is narrower than "no perturbation": the tax is uniform across Lua functions and cancels out of a SHARE, which is measured — across a 16x rate change the split reads 39/39/41% and 39/39/40%. Compiled in and disarmed it is free on both boards.

### The GC lead did not pay

Prompted by moss moss holding a 1 MB Lua heap from 141 lines of source (against 151 KB for another port and 75 KB for a shim-less Lua cart), the collector was suspected and measured directly rather than inferred. Stopping it outright buys almost nothing: moss moss 19.0 → 19.0 / 18.0 → 18.5, low mem sky 25 → 26 / 31 → 31, dank tomb 29 → 30 / 30 → 30. An incremental collector's cost tracks allocation rate, and that megabyte is mostly long-lived. `lua_gc_mode` shipped anyway, since instruction sampling cannot see collection and the wall clock can.

**Generational mode is a smaller real win, left as a knob:** moss moss 19 → 20 and 18 → 20, heap 1620 → 1104 KB and 1426 → 1074; dank tomb heap 675 → 568 and 810 → 506. A 30% heap cut matters on a board where moss moss barely loads, but defaulting it is a roster-wide decision, not one four p8 ports get to make. A lazier incremental (pause 400, stepmul 200) gained nothing anywhere.

### The one fix the evidence supports: `split()` in C

Prototyped with a modified copy of the importer outside the tree and the cart regenerated from its own `.p8.png`, so the control is byte-identical but for the title:

| | T-Deck | Guition S3 |
|---|---|---|
| moss moss, shipped | 19.5 | 18.75 |
| moss moss, `split` in C | **22.5 (+15%)** | **22.0 (+19%)** |

Shim share 39% → 0%; Lua calls a frame 2310 → 1619; C calls 5366 → 3817. It belongs in moy-spec's `moy_p8.c` beside `__moy_tonum`, bound as `split = __moy_split`, and re-vendored. Nothing else at this boundary is worth taking: `srand`/`rnd` would return about a percent of a frame on one cart, `__p8_lut_span` belongs to a cart already at its ceiling, and pico off road has no shim cost to recover.

**A bug worth carrying forward.** The first C `split` tested `lua_isnoneornil(L, 2)` AFTER `luaL_tolstring` had pushed the stringified first argument, so a one-argument `split"91,51,..."` saw that pushed copy at index 2 and the string became its own separator. It survived 31 unit cases, 6000 fuzz cases and all 212 split literals in the cart, because every one of those passes three arguments and the cart passes one. Arity is part of the input; the fuzzer varies it now.

### nikola-j — 2026-09-10

## The p8 bit lane was two lanes, and the wrong one ran the operators

`moy-spec 87f7620` + `9eb5f61`, moybyte `e843483`.

PICO-8 spells one lane two ways — the manual's *"operator versions are also
available"* — and this port had two implementations of it. The nine VERBS
(`band`, `shr`, `rotl`, …) worked on the 32-bit fixed image, fraction
included. The nine OPERATORS (`__p8_band`, `__p8_shr`, …) floored each operand
onto Lua's integer instruction. `shr(3, 1)` answered **1** from one and
**1.5** from the other, which is not a thing PICO-8 can do.

It stayed green because `p8lib.moy` pinned the two *copies* of the floored
reading — the C one and a Lua transcription of it — to **each other**, and
neither to PICO-8. That missing edge is now its own check: `p8_port_check`
extracts each verb's body from `p8_lua_port.SHIM` and from the cart's `L_*`
twins and demands they match.

**Three more readings were wrong in BOTH lanes** and went with it:

| | was | is |
|---|---|---|
| `-2 >> 1` | 2147483646 (logical) | −1 (arithmetic, as p8's is) |
| `~3` | −4 | −3.0000153 |
| `3 >> 1` | 1 | 1.5 |
| `1 << 15` | 32768 | −32768 |

…plus the porter leaving `>>`, `>>>`, `<<` and unary `~` as bare Lua
instructions on provably-integer operands, which is exactly the case those
rows describe. Only `&`, `|` and `^^` keep the bare instruction now: they are
the three that can neither reach the fractional half nor overflow the image.

**What it buys.** px9 — zep's gfx/map compression, and the only compression
library the BBS uses (81 hits, 16 projects, ~0.8% of `.p8` files on GitHub;
`pxa_decomp` has **0**). Its current generation caches 8 bits at a time, so
the running value never spans more than 15 significant bits and float32 holds
it exactly — it failed here for no reason but the floor. `tests/
test_import_p8.py` runs px9's own bit reader over real bytes through the
Player against exact 32-bit fixed point; under the old reading **32 of 40
reads disagree**.

celeste 2 stays refused, and now for a reason worth writing down: its 2021 px9
caches SIXTEEN bits and spans up to 31, which needs exact integers, not
correct semantics. That is the cart the owner saw drawing "only clouds" —
`_shifts_by_16`'s own comment predicted the symptom verbatim.

`ord` stays on the decoder list that refuses a cart: dropping it would move
nimudazus from refused to gaps, and nimudazus does not run.
