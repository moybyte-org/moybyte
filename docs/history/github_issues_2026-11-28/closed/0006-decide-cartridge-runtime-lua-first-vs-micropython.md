# #6 — Decide cartridge runtime: Lua-first vs MicroPython (open)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-07-03
- **Closed:** 2026-06-29
- **URL:** https://github.com/moybyte-org/moybyte/issues/6

## Description

Plan v0.4 calls for Lua as the primary fantasy runtime with MicroPython as the lab/advanced option, but the device console currently runs MicroPython (kid_runtime).

This is still an open product decision (Plan v0.4 sections 6-7). Decide and document before building more userland.

## Comments (9)

### nikola-j — 2026-06-26

**Decision-support analysis (orchestrator-reviewed).** An agent surveyed the actual v0.4 code against the doc + the #13/#11 compatibility analyses; I verified its load-bearing facts (there is **no Lua anywhere in tracked code** — only design-doc/README aspiration; and §3's manifest already carries a `"runtime"` field, the clean seam for a future Lua cart type). **This informs the decision; it doesn't make it — the runtime/brand identity is your call.**

**Recommendation:** decide **Python/MicroPython-first for v1**, and record that **Lua may be added later as an optional *second* cart type** (via the existing `manifest.runtime` seam) — *only if* running unmodified PICO-8/TIC-80 *source* becomes a committed goal. **Not** a Lua-first rewrite.

**Why, in three points:**
1. Python-first is **100% shipped** (the whole shared console + on-device editor + every `.kcart`); Lua-first is **100% aspirational** (zero Lua in the repo). The doc's "Lua-first" was a pre-spike intuition, and the MicroPython spike **removed the one technical argument** for it (the FPS wall was native-C, not Python).
2. The runtime is **orthogonal to performance** (the FPS lever is native `map()`/#32, runtime-agnostic) **and to the API** (the verbs are identical from Python or Lua). Lua buys essentially one thing the API can't: running unmodified PICO-8/TIC-80 *source* — explicitly non-v1.
3. **Reversibility:** Python-first is free + reversible (you can always add Lua beside it). Lua-*only* is the one-way door (rewrite the console, editor, and every cart; break host==device). Don't walk through it for a non-v1 benefit.

Full analysis (options A/B/C, honest Lua-on-ESP32 costing, what each unlocks) below.

---

# Issue #6 — Decide cartridge runtime: Lua-first vs MicroPython

Decision-support analysis for `nikola-j/kidcode`. Read-only survey of the actual v0.4 code
against the design doc and the two compatibility issues (#13 PICO-8, #11 TIC-80) that name
this as their blocker. **This informs the owner's decision; it does not make it.**

---

## Bottom line (3 lines)

1. **Recommended direction: stay Python/MicroPython-first now (Option A), and treat Lua as an
   optional *second* cart type added later only if PICO-8/TIC-80 *source* compat becomes a real
   goal (Option C).** The whole shared console (`console.py`/`editors.py`/`kid_carts.py`) is
   Python today and works on host == device; the doc's "Lua-first" was a *strategic-intuition*
   call made **before** the MicroPython spike, and the spike then **removed the one technical
   argument for it** (perf was native-C-bound, not Python-bound — per the memory note).
2. **The runtime choice is mostly orthogonal to performance and to the API contract.** The real
   FPS lever is native primitives / `map()` (#32), which is runtime-agnostic; and the API ("the
   contract is the API, the language is the implementation") is already the same verbs whether
   reached from Python or Lua. So Lua buys essentially **one thing the API can't**: running
   *unmodified* PICO-8/TIC-80 Lua source (#13/#11) — a "later experiment," not v1.
3. **Reversibility:** keeping Python is **fully reversible** and low-risk (you can always add a
   Lua cart type beside it). Ripping the working Python console out to go Lua-*only* is the
   **one-way door** — it throws away the shipped shared console + on-device editor (#3, just
   closed) + every existing `.kcart` for a feature (source compat) the product explicitly lists
   as non-v1. Don't walk through that door now.

---

## 1. Current reality (grounded in code, not the doc)

- **v0.4 carts are Python.** A cart's `main.py` is run by
  `exec(compile(self.cart["src"], "<cart>", "exec"), ns)` in `runtime/console.py`
  `Workstation._start` (~L555–579), with `ns` = the dict from `make_api(...)`. The cart defines
  free functions `_init()` / `_update(dt)` / `_draw()`; the frame loop calls `_update` then
  `_draw` (console.py ~L1375). Lifecycle is PICO-8-shaped, not TIC-80's `TIC()`.
- **The device is MicroPython; the host is CPython** — but they run the **same Python source**.
  `build.sh` (L111–125) copies `runtime/console.py`, `editors.py`, `audio.py`, `kid_carts.py`
  into the firmware `modules/` tree and freezes them (`freeze(..., opt=3)`, L151/158). The cart
  API differs only in backend: `runtime/host_app.py` `make_api` (~L138) vs
  `firmware/.../modules/kid_runtime.py` `make_api` (~L201), verified identical key sets by the
  #11/#13 analyses.
- **There is no Lua anywhere in the repo.** Grepping the whole tree for "lua" returns only
  design-doc prose, the `runtime/README.md` + `CLAUDE.md` "eventually a Lua VM" aspiration, and
  a vendored esp-idf example. Zero Lua VM, zero Lua build wiring, zero `.lua` carts. **Lua-first
  is 100% aspirational; Python-first is 100% shipped.**
- **The native layer is VM-neutral.** `native/kc_gfx/modkc_gfx.c` exports four kernels
  (`fill`, `fill_rect`, `blit565`, `pack_strip`) over raw RGB565 buffers; `kc_compositor` /
  `kc_alloc` / `kc_sd` likewise. These are MicroPython C-extension modules *today*
  (`MP_DEFINE_CONST_FUN_OBJ_*` + `mp_obj_dict`), but the **pixel kernels themselves are plain C
  on `uint16_t*`** — they'd back a Lua runtime equally well; only the binding shim is MP-shaped.

## 2. What the design doc claims vs. what's built

`KidCode_Console_Plan_v0_4.md`:
- §1.4 declares **"Lua-first fantasy runtime, MicroPython as lab/advanced option."** Reasons
  given: smaller embedded VM, cleaner cart lifecycle, easier sandboxing, PICO-8/Picotron culture
  fit. MicroPython kept for hardware learning / parents-schools / Python Lab.
- §6 ("Lua strategy") is entirely aspirational: §6.1 shows a Lua `_init/_update/_draw` target,
  §6.3 "one Lua state per cart, clean unload, crash one cart not the desktop," §6.4 lists a Lua
  API (`cls/pset/line/rect/spr/map/pal/camera/clip`, `btn/key/touch`, `sfx/music`,
  `store/fetch`, `desktop.*`).
- The doc's own **status header (L65–69)** already concedes the gap: *"the plan called for
  Lua-first… In practice the console is MicroPython, and we adopted TIC-80 draw conventions
  rather than a Lua VM (#11). A Lua VM / full TIC-80 runtime… [is deferred]."*

So the doc's recommendation predates the build, and the build (correctly, pragmatically) went
the other way. The **decisive new fact** is in the MicroPython-spike memory note: Lua-first was
chosen "on strategic intuition *before* the spike reported; the spike **removed the only
technical argument** for that choice" — it proved MicroPython boots/draws/runs kid carts on the
T-Deck and that the ~13 ms/frame wall was native-C (LVGL rotation), **not Python**. That makes
runtime identity an **open product/brand call, not a technical one.**

## 3. The three options, concretely against the *current* Python console

### Option A — Stay MicroPython/Python-first (status quo, formalized)
- **What it means:** carts stay Python `main.py`; `exec`/`compile` model unchanged; the shared
  console and on-device editor (#3) stay as-is. You *document the decision* (which is what #6
  literally asks) and update §1.4/§6 of the doc to match reality.
- **Cost:** ~zero engineering. Mostly a doc + branding decision.
- **What you give up:** running unmodified PICO-8/TIC-80 *source*. (You keep palette/sprite/asset
  compat, which is language-independent — see #13: KID64 idx 0–15 *are* PICO-8's palette, the
  sprite sheet *is* `__gfx__` format.)

### Option B — Lua-first (replace Python)
- **What it means:** embed a Lua VM, rewrite the cart-facing API as Lua bindings over the native
  kernels, and — the expensive part — **either port the entire shared console UI to Lua or keep
  it in MicroPython and run Lua only for carts** (a split-brain runtime). Every existing `.kcart`
  (`system_carts/*`) must be rewritten; the just-closed on-device code editor (#3) is
  Python-oriented and would need rework.
- **Cost:** Large. New VM in the build, new bindings for the whole `make_api` surface, port/replace
  the console, rewrite all seed carts, redo the editor's language model.
- **What you gain over A:** PICO-8/TIC-80 source compat (still needs the preprocessor + missing
  subsystems per #13/#11 — Lua alone isn't enough), and "Picotron culture fit."

### Option C — Both: Python now, add a Lua cart *type* later (recommended posture)
- **What it means:** keep everything as Option A. Later, when/if source compat is a committed
  goal, add Lua as a **second cartridge runtime** keyed off the manifest (the doc *already*
  anticipates this — §3 example manifest has `"runtime": "lua"`, `"main": "main.lua"`). The
  console stays Python; a Lua cart is just another thing the launcher can run, dispatched on
  `manifest.runtime`. Native kernels are shared by both.
- **Cost:** zero now; the Lua-VM cost (below) only when you choose to. The manifest already has
  the seam.
- **This is A today with the door to B's *benefit* left open, without B's one-way demolition.**

## 4. What Lua on the ESP32 would actually take (the honest costing)

If Lua is ever pursued (B or the later half of C), here's the real shape on the T-Deck (ESP32-S3,
8 MB PSRAM, MicroPython via the `lvgl_micropython` build):

- **Embedding the VM.** Lua 5.4 core is small (~200–300 KB flash, tens of KB base RAM) and pure
  C89 — it builds for ESP32 (eLua / NodeMCU / Lua-RTOS precedent). It would be staged into the
  `lvgl_micropython` `ext_mod` tree like `kc_gfx` (a new `native/kc_lua` C module wrapping
  `lua_State`), built with the same ESP-IDF 5.5 toolchain. **Flash/RAM budget is not the
  blocker** on 8 MB PSRAM; the blocker is the *integration surface*.
- **Calling the native kernels.** A Lua cart calls `spr()/map()/cls()` → Lua C-functions
  (`lua_register`) that read args off the Lua stack and call the **same** `kc_gfx` kernels the
  MicroPython API calls. The kernels are VM-neutral C, so this is a second thin binding layer,
  not a second renderer. Manageable, but it's a *parallel* maintenance burden: every API verb now
  has a Python binding *and* a Lua binding, and the host sim would need a Lua path too (or stay
  Python-only, breaking the host==device guarantee for Lua carts).
- **Coexisting with the Python-frozen console.** The console UI (launcher, editors, cards) is
  frozen MicroPython. Running a Lua cart from it means: MicroPython console → hand the framebuffer
  + input to a `lua_State` → run the cart's `_update/_draw` → return. Two GCs, two heaps, one
  shared framebuffer. Doable (it's the §6.3 "one foreground Lua cart" model) but it is genuinely
  two runtimes resident at once. The **Stop/Home watchdog** the doc wants (§6.3, "runaway script
  interruptible") is also new work — MicroPython has `mp_sched_exception`; Lua needs a debug-hook
  line-count interrupt.
- **The host story.** The fast-dev-loop host (`tools/simulate_desktop.py`, CPython) has no Lua. A
  Lua cart type breaks "the same `.kcart` runs on host and device" unless you also embed Lua in
  the host (e.g. `lupa`/`lua` via FFI) — added host complexity, or accept device-only Lua carts.

**Biggest risks/costs, flagged honestly:** (1) **two binding layers + two host paths forever** —
the real ongoing tax, not the VM itself; (2) **the device SPI/SD fragility** (CLAUDE.md "hard
constraints") means any new resident subsystem near the display loop is high-risk to integrate;
(3) **source compat is a trap** — Lua gets you the *language*, but #13/#11 show you still need the
PICO-8 preprocessor + `map/pal/camera/peek/poke/sspr/fget` etc. before real carts run, so "add
Lua" ≠ "run PICO-8 carts."

## 5. What each option actually unlocks (and what it doesn't)

| Concern | Python-first (A/C-now) | Lua (B / C-later) |
|---|---|---|
| **Run our own `.kcart` carts** | ✅ shipped, host==device | would need full port |
| **PICO-8/TIC-80 *asset* compat** (palette, `__gfx__` sprites, sfx) | ✅ already ~70% by construction (#13); language-independent | same (asset import needs no VM) |
| **PICO-8/TIC-80 *source* compat** | ❌ (the only real gap) | ✅ *language*; still needs preprocessor + missing subsystems |
| **On-device editor (#3, closed)** | ✅ Python-oriented, done | needs a Lua-aware editor |
| **Kid-friendliness as a first language** | Python is the dominant teaching language; familiar to parents/schools/CS classes | Lua is terse and game-flavored (PICO-8 culture) but a niche first language |
| **Performance / FPS** | bottleneck is draw-call dispatch; fix is native `map()`/#32 | **identical** — same native kernels, same bottleneck |
| **Sandboxing** | portable-subset gate exists for `.kcproj`; v0.4 carts are `exec`'d (needs a watchdog regardless) | Lua slightly easier to sandbox per §1.4, but both need the same Stop/watchdog work |
| **Effort to adopt** | ~0 (document) | Large (VM + bindings + console port + cart rewrites) |

**Key reframings supported by the code/issues:**
- **Perf is orthogonal.** #32 is explicit: a native `map()` is "the single biggest lever… independent
  of the runtime decision (#6)." The spike memory note agrees: the FPS wall was native C, not the VM.
  *Do not choose the runtime for speed.*
- **The API is the contract, the language is the implementation** (CLAUDE.md indexed-canvas
  contract). #11 and #13 both independently land on the same v1 flagship — a **map/tilemap system
  (#32)** — and both say "do NOT block on Lua; keep Python; design verbs a future Lua VM can expose."
  Two independent analyses converging on "runtime is not the blocker for the valuable work" is the
  strongest signal here.
- **Kid-first is a *product* argument for Python.** This is a kids' console; Python is the most
  common first/teaching language and the one parents/schools recognize (doc §1.4 itself lists this
  as why MicroPython is kept). Lua's advantage is *culture fit with PICO-8*, which matters only if
  source compat is a goal — and source compat is explicitly non-v1 (#13/#11, doc §1.7/§2.4).

## 6. Recommendation (informing, not making, the call)

**Adopt Option C's *posture*: formally decide "Python/MicroPython-first" for v1 (Option A), and
record that a Lua cart *type* may be added later via the existing `manifest.runtime` seam — only
if/when running unmodified PICO-8/TIC-80 source becomes a committed goal.**

Reasoning:
- It matches what's **actually built and working** (shared console, on-device editor, all seed
  carts) and what the spike learned (no perf reason for Lua).
- It keeps the **valuable, runtime-agnostic** work (native `map()`/#32, the missing API surface
  from #11) completely unblocked — that work is where the kid-visible wins are.
- It picks the language a kids' console should arguably lead with (Python), while not foreclosing
  the PICO-8-culture path.
- The doc's own §3 manifest already carries `"runtime"`, so a future Lua type is a *clean addition*,
  not a rewrite — the cheapest possible way to keep B's upside available.

**Concrete #6 close-out:** this issue asks to "decide and document before building more userland."
The decision can be made today at **~zero engineering cost**: pick Python-first, update doc §1.4/§6
to reflect that Lua is a *possible future second cart type* (not the primary), and note Lua is
gated on a future commitment to source compat. That unblocks #11/#13's actionable halves (asset
import + the map system) immediately.

**Effort / risk:**
- Option A / decision + doc update: **trivial**, no code, **fully reversible**.
- Adding the Lua cart type later (C-later): **Large** but **additive and isolated** (new
  `native/kc_lua` + Lua bindings + manifest dispatch); does not touch the working Python path.
- Option B (Lua-only replacement): **Large + one-way door** — discards shipped, working code for a
  non-v1 benefit. **Not recommended.**

**Reversible vs. one-way:**
- Reversible: deciding Python-first now (you can always add Lua beside it).
- One-way door: replacing the Python console with Lua (you'd rewrite the console, editor, and every
  cart, and break host==device unless you also embed Lua in the host).

---

## Key files / evidence
- `runtime/console.py` — `Workstation._start` (~L555–579, `exec(compile(...))` cart model);
  frame loop `_update`/`_draw` (~L1375).
- `runtime/host_app.py` `make_api` (~L138) / `firmware/.../modules/kid_runtime.py` `make_api`
  (~L201) — identical cart API, different backend (the host==device contract).
- `firmware/.../build.sh` L111–125, 151/158 — stages `runtime/*.py` into device `modules/` and
  freezes them (why the device runs the *same* Python).
- `native/kc_gfx/modkc_gfx.c` — VM-neutral RGB565 kernels (`fill`/`fill_rect`/`blit565`/
  `pack_strip`); MicroPython-bound today, plain C underneath → could back either runtime.
- `KidCode_Console_Plan_v0_4.md` §1.4 (Lua-first claim), §6 (aspirational Lua strategy/API),
  status header L65–69 (concedes it's MicroPython in practice), §3 manifest example
  (`"runtime": "lua"` seam, L427–428).
- Memory note `kidcode-strategy-and-open-decisions.md` — **decisive**: Lua-first chosen on
  intuition pre-spike; spike exonerated MicroPython on perf → runtime identity is an open
  *product* call, not technical.
- Issues: **#6** (this), #13 (PICO-8 — ~70% asset-compat free, source needs Lua = blocked on #6),
  #11 (TIC-80 — "don't block on Lua, keep Python, flagship is map/#32"), #32 (native `map()` —
  "biggest FPS lever, independent of #6"), #3 (on-device code editor — closed, Python-oriented).

### nikola-j — 2026-06-26

**Decision recorded (owner, 2026-06-26): Python/MicroPython-first for v1**; Lua kept as a possible future *second* cart type via the manifest `runtime` seam — not a Lua-first rewrite. Rationale in the analysis above. Leaving open as the decision record until you want it closed.

_Status by the autonomous build loop — left OPEN intentionally; close only after on-device testing._

### nikola-j — 2026-06-27

The **60fps goal** (current S3 hardware) makes this decision concrete: low-res framebuffer gets us ~30fps but Python stays the wall (the `map()`=12fps finding shows per-frame MicroPython cost, not draw calls, is the blocker). PICO-8 hits 60fps on weaker hardware with **Lua** (~10× faster than MicroPython). So the runtime choice is now gated by a measurable question — can tiny-Python-frames + native engine primitives fit 16ms, or do we need Lua? Research + decision doc in progress (`docs/perf_60fps_architecture.md`); see #44.

### nikola-j — 2026-06-28

**Perf data point for the runtime decision (from #43 DRAWBRK instrumentation, device-measured):** per-frame cart *logic* (`_update`) is only **~1-2ms** — the per-frame draw cost is dominated by pixel/bandwidth (PSRAM `cls`/fills + the ~20ms SPI flush) and, before it was cached, chrome draw-calls. So the **MicroPython interpreter is NOT the on-device FPS bottleneck** — switching the cart runtime to Lua/native would buy ~0 FPS. The runtime choice should be decided on other axes (authoring model, sandboxing, ecosystem), not performance.

### nikola-j — 2026-06-28

**Data point from #43 (now closed): the runtime is NOT the FPS bottleneck for current carts.**

After the flush overlap + native draw primitives landed, DRAWBRK now splits each frame into `logic / render / audio / chrome`. Measured on-device across all built carts:

- cart `_update` (the MicroPython game logic): **<3ms** everywhere (often <1ms).
- `render` (pixel fill: cls/map/spr_batch/circ/line): **15-30ms** — the whole frame.

So FPS is gated by **pixel fill**, not interpreter speed. A faster runtime (Lua/native) would **not** move FPS for these carts — it'd only help if a cart's per-frame logic were heavy (hundreds of entities + collision), which none currently are.

This removes "60fps action games need a faster runtime" as an argument for switching off MicroPython (it was raised in #43). The real FPS lever is **less pixel work** (scroll engine #54 / lower internal resolution), not the runtime. The runtime choice should be decided on other merits (authoring model, Lua-vs-Python ergonomics, #44 engine direction) — not perf.

### nikola-j — 2026-06-29

Closing — the decision is made and documented: **Python/MicroPython-first for v1**, with Lua kept as a possible future *second* cart type via the `manifest.runtime` seam (not a Lua-first rewrite).

Reinforced since by #43's on-device measurements: per-frame cart logic is only ~1–2ms and frames are pixel-fill/flush-bound, so the runtime is **not** the FPS bottleneck — there is no performance argument left for switching off MicroPython.

Reopen only if running *unmodified PICO-8/TIC-80 source* ever becomes a committed goal — that's the single thing that would justify adding a Lua cart type beside Python.

### nikola-j — 2026-07-03

## On-silicon Lua measurement (XIAO ESP32-S3, the mpy-reference board)

Standalone IDF spike: vanilla Lua 5.4.7 running sakura's exact `_update` (120 petals of float physics), plus the same loop in plain C, on the same XIAO ESP32-S3 at 240MHz with the same MINIMUM cache config (16KB icache / 32KB dcache) that measured MicroPython at 13.5 ms/frame:

| runtime | ms/frame | vs MicroPython |
|---|---|---|
| C (`-O2`, sin LUT) | 0.079 | 172x |
| **Lua 5.4.7 (vanilla, unboxed doubles)** | **2.69** | **5.0x** |
| MicroPython (same board, measured earlier) | 13.5 | 1x |

- x86 measured 9.2x; on-silicon compresses to **5.0x** (flash/cache pressure hits Lua too) — still transformative: sakura's logic under Lua would be ~2.7ms, making the cart flush-bound (~40-50fps) instead of logic-bound.
- Lua's register VM + contiguous stack frames make the MicroPython frame-spill pathology (#63) structurally impossible — no per-call heap allocation, no warm-heap collapse.
- Next step if we pursue: minimal dual-runtime bridge spike — one `lua_State` on-device, `spr`/`cls`/`btn` as `lua_CFunction` twins feeding the SAME batch-queue protocol (it's VM-neutral by design), one demo cart. Console stays Python; carts get a language choice (TIC-80 model).

Spike source: standalone IDF project (Lua as an IDF component), rebuilt from the session transcript after a scratchpad wipe; flashed via the XIAO B-button ROM entry.

### nikola-j — 2026-07-03

## Bridge spike: a Lua cart drives the real batch protocol at 3.7ms/frame (hardware)

Follow-up to the 5.0x measurement — the next question was whether a Lua cart can feed the console's existing VM-neutral draw protocol, and what the API calls cost. Built as `experiments/lua_bridge/` (commit 732e28a) and measured on the same XIAO S3 / minimum-cache config:

```
BRIDGE RESULT: update=2.661 ms  draw=1.005 ms  full_frame=3.726 ms  sprites=120  checksum stable
```

- `spr`/`cls`/`btn`/`camera` as `lua_CFunction`s appending int16 quads into the **exact** `[next, colorkey, scale, token, (tile,x,y,flip)*N]` array `moy_runtime`/`moy_gfx` use; a C `end_frame()` drains it (checksummed).
- A **fully bridged sakura frame** — 120-petal physics + 120 `spr()` pushes + drain — is **3.726ms**, i.e. **3.6x faster than MicroPython's bare `_update` alone** (13.5ms) on this board. Per-`spr()` upper bound ~8.4µs (bundles `cls` + the Lua loop + two `math.floor`).
- One protocol deviation, flagged in-source: camera folds into x/y at append time; production applies it at `blit_batch` time. Irrelevant for these numbers (sakura never calls `camera()`), matters for multi-writer scenarios.

Remaining unknowns for a production Lua cart type: Lua heap sizing/GC behavior on-device alongside the MicroPython console, `_init`/`pmem`/`btn` real wiring, and host parity (lupa). The protocol question is answered: the batch queue is genuinely VM-neutral in practice, not just by design.

### nikola-j — 2026-07-03

## GC + memory measurement: the integration unknowns are closed

Same board/recipe, tracked `lua_Alloc` watermark, two fresh states (default GC vs stopped+manual collects), 3 identical captures:

```
GCMEM RESULT: heap_warm=41.1kB heap_steady=41.1kB peak=41.1kB frame_gc_on=3.744 frame_gc_off=3.720 full_collect=0.379 ms
GCMEM DETAIL: collect_avg=0.298 ms collect_max=0.379 ms collects=33
```

| question | answer |
|---|---|
| Total memory for a real bridged cart (full stdlib open) | **~41 kB**, flat over 2000 frames, load-time peak = steady state |
| Incremental GC share of a frame | **~24 µs (~0.6%)** |
| Worst full-collect pause | **0.379 ms** |

The contrast with the MicroPython side is the headline: the console's gc.collect costs **66–143 ms** (live-set-bound, the source of visible hitches); a Lua cart's *worst full* collect is **0.38 ms** — ~300x smaller, sub-frame at any fps. Unboxed 5.4 numbers mean a sprite-game frame generates almost no garbage. Caveat: string-heavy carts would churn more; not measured.

**Where #6 stands now, all hardware-measured:** protocol bridged (3.7ms full frame), speed 5x, memory ~41kB, GC negligible. What remains is product work, not feasibility: `runtime` manifest seam, `_init`/`pmem`/`btn` wiring, a PSRAM `lua_Alloc`, host parity (lupa), and the decision itself (per the 2026-06-26 call: Lua stays a future *second* cart type; nothing here forces that timeline, it just removes every technical excuse).
