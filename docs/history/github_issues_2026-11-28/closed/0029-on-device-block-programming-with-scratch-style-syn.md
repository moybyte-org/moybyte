# #29 — On-device block programming with Scratch-style syntax (rung between icons and code)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-27
- **Closed:** 2026-06-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/29

## Description

## On-device block programming with Scratch-style syntax (rung between icons and code)

KidCode's learning ladder needs a middle rung:

1. **Pre-literate icon UI** (~5yo) — tap picture cards to tweak a cart (#15).
2. **Block programming** (~6–9yo) — *this issue*. Snap visual blocks together; no syntax to type, minimal reading.
3. **Real code** — the on-device text editor (#3) with highlighting + inline errors (#24).

Right now there's a hard cliff from "tweak config cards" to "write Python." Block programming bridges it.

### Direction: borrow Scratch's *syntax/look*, build the editor *natively on-device*

The goal is **familiarity, not the Scratch engine**: a kid who's seen Scratch at school should instantly recognize the blocks. So adopt Scratch's **visual grammar**:
- block **shapes**: hat blocks for events (`when …`), stack blocks, C-blocks that wrap a body (`if`, `repeat`/`forever`), reporter ovals for values, boolean hexagons for conditions;
- color-coded **categories** (Motion / Looks / Control / Sensing / Variables / Sound);
- snap-together stacking.

But **implement it ourselves** in the shared console — rendered with the v0.4 indexed canvas, MicroPython-safe, host == device. Do **NOT** embed Blockly/Scratch-Blocks here (those are web/JS and can't run on the ESP32). *(The "embed the real Blockly/Scratch engine in a browser and compile to .kcart" approach lives in #22, the web editor — complementary, full-fidelity authoring path.)*

### What to build (v0.4, on-device)

1. **A `menu_view == "blocks"` editor** in `runtime/console.py`, alongside `cards`/`code`/`paint` — touch/trackball-first: pick a block from a category palette, it snaps onto the stack; tap to edit a number/dropdown. No keyboard needed to place blocks. Reuse the `_glyph` icon vocabulary; keep reading minimal.
2. **A block model + codegen to the v0.4 API.** Reuse the existing `kidcode_blocks/schema.py` block set as the seed (`if_button`, `if_touching`, `move_sprite`, `set_var`/`change_var`, `draw_sprite`, `text`, `beep`, `wait`, `clear`, events `update`/`draw`) but **map/extend it to the v0.4 indexed cart API** (`cls/pix/line/rect/spr/print/btn/btnp/touch/cfg/...`) and Scratch-style categories. The old `kidcode_blocks` compiler targets the legacy `.kcproj` runtime, so it's reference, not a drop-in.
3. **Storage + round-trip.** Save the block tree in the cart (e.g. `blocks.json` beside `main.py`); regenerate `main.py` on save so it runs on the same runtime as every cart. Re-opening returns to the blocks intact. "See the code" → show the generated Python in the existing code editor (blocks → code peek; code → blocks is out of scope).

### Acceptance criteria (v1)

- A kid builds a small game (move a sprite with buttons, collect a thing, keep score, beep) entirely by snapping Scratch-style blocks **on the device** — no typing.
- The block program is saved in the cart and runs on **both** host (`simulate_desktop.py`) and device via the v0.4 indexed API.
- Re-opening the cart returns to the block editor with the program intact.
- MicroPython-safe; host == device (shared `runtime/` frozen into firmware).

### Open questions

- Block palette scope for v1: keep small, matching the existing `BLOCK_TYPES`.
- On a 320×240 trackball/touch screen, how much of Scratch's drag-and-drop translates? Likely a simplified tap-to-add + vertical stack rather than free-canvas dragging.
- Codegen target: Python now (matches the cart runtime); revisit Lua if a cart VM lands (#6/#13).

Related: #22 (web editor — home of the *real* Blockly/Scratch-engine authoring path), #15 (icon UX, rung below), #3 (code editor, rung above), #24 (highlighting/errors), #16 (audio — `beep`/`sfx` blocks). Reuses `kidcode_blocks` as the block-model seed (why we're keeping the `.kcproj` SDK).

## Comments (10)

### nikola-j — 2026-06-26

**Decided (owner): structured-outline interaction** — a vertical script of nested colored blocks; cursor nav (▲▼/trackball), press A to insert from a category menu, **no dragging** (Scratch's *look*, device-friendly mechanics; matches the earlier 'same syntax/look, not same working' steer).

**Defaults:** compiles to **Python** (`blocks.json` is the cart source → generates `main.py`; one-way 'graduate to code' via the code editor #24); **Scratch-flavored vocabulary** mapped to the v0.4 API (events on-start/update/draw, control if/else/repeat/forever/wait, draw cls/spr/print/rect/…, input btn/btnp/touch, variables + math, sound sfx/beep); **320×240-first** then folded into the #39 responsive-editor convention; outputs a normal `.kcart` (a rung in the icon→block→code ladder, not a replacement).

**Build split (to avoid a console.py collision with #39 step 1):**
- **Part 1 (building now):** the block model + blocks→Python **compiler** + vocabulary as a shared MicroPython-safe module + tests — no UI, parallel-safe.
- **Part 2 (after #39 step 1 merges):** the structured-outline **editor UI** in console.py/editors.py, on top of the stable Part-1 compiler.

### nikola-j — 2026-06-26

**Part 1 landed + on master.** `runtime/blocks.py` — the block model (`{t,p,c}` tree + program schema), a Scratch-grouped vocabulary catalog (events/control/draw/input/variables/operators/sound, each mapped to the v0.4 API with per-category colors for the look), and `compile_blocks()` → a real MicroPython-safe `main.py` (lifecycle funcs, global-hoisting, bounded `forever`, expression trees). `blocks.json` store with **compile-on-save**. 382 tests (21 new: round-trip, every category compiles-and-runs, end-to-end cart run). **console.py untouched** (parallel-safe). Part 2 (structured-outline editor UI) builds on this + #39 step 1.

### nikola-j — 2026-06-26

**Part 2 dispatched** — the structured-outline editor UI (console.py/editors.py), built on Part 1's `runtime/blocks.py` catalog/compiler + #39 step 1's responsive console.

### nikola-j — 2026-06-26

**Part 2 landed + on master — #29 complete.** Structured-outline block editor: Scratch-style colored blocks (events/control/draw/input/variables/math/sound), cursor nav (▲▼/trackball/touch, no dragging), insert menu (category→block), inline slot editing (number/dropdown/variable/expr), **SAVE = compile-on-save** (blocks.json + main.py in lockstep), **CODE = graduate-to-code** (opens the generated main.py in #24). A **BLOCKS** button on the tool bar. `forever`/`wait` carry kid-facing hints (bounded loop / per-frame pause). A block-authored cart runs normally. **401 tests.** Built 320×240-first; its responsive pass folds into #39 step 2. The icons→blocks→code middle rung is now in. Left OPEN for device test.

### nikola-j — 2026-06-26

🛠️ **Two device-test bugs found → fix in progress.**
1. **Data loss (high):** opening BLOCKS on a cart that already has Python **erases the code**. → guard so block-SAVE never silently clobbers hand-written code (gate/disable BLOCKS on a plain-Python cart, or require explicit convert).
2. **Variable UX:** no obvious way to **add + name a new variable**. → a clear "new variable" flow in the Variables category.
Dispatched a fix agent (host-tested, shared `runtime/`, regression test for the data-loss path). Will report repro steps when it lands.

### nikola-j — 2026-06-26

✅ **Both fixes merged to master** (in `df5cb96`). 416 tests green (incl. a regression test proving a hand-written cart's main.py is NOT lost).

- **Data-loss guard:** opening BLOCKS on a cart whose `main.py` is hand-written (no `blocks.json`, not the new-cart template, no block marker) now enters **PROTECTED mode** — SAVE refuses ("CART HAS CODE -- not saved") and CODE/graduate opens your **existing** code instead of compiling empty blocks over it. Block-authored + brand-new/template carts round-trip exactly as before.
- **Create + name a variable:** the Variables category (and the `{var}` slot picker) now lead with **"+ new variable"** → creates a default-named var and opens an on-screen **name prompt** (type a name, A/Enter confirms, X cancels, DEL backspaces; names sanitized to safe identifiers). The new var is usable in set/change/expr slots and compiles into the Python.

**Host repro** (`python tools/simulate_desktop.py --scale 3`):
- *Guard:* open a code cart (e.g. `--cart system_carts/star_catcher.kcart`), run it, open **blocks** → status reads "CODE LOCKED -- can't blockify"; SAVE → "CART HAS CODE -- not saved"; CODE → shows your original code (not "# Made with KidCode blocks").
- *Variable:* open a new/blank or block-authored cart → blocks → on a `+` row press **Z** → **Variables** → **"+ new variable"** → type `lives`, Enter → insert a **set** block, pick `lives` in its slot → SAVE → CLOSE to run.

(Host: arrows = cursor, Z = A, X = B, Enter = run.) Left OPEN for your device test.

### nikola-j — 2026-06-26

🛠️ Re-opening the variable-naming fix — a device-test bug remains. The name-entry prompt **flashes for a split second and the variable keeps its default name (var, var2, …)** — you can't type the name.

Root cause: the input that *selects* "+ new variable" (the A-button press edge, or a touch click which is held for one frame) **carries into the just-opened name prompt's first frame** and immediately triggers its commit (`i.pressed("a")`/pointer hit) → closes with the default name. (The earlier text-mode latch fix made typing itself work, but the *opening* event still leaks in.) Dispatching a fix: neutralize the triggering input when the prompt opens (clear button edges + pointer click, and/or ignore commit/cancel on the prompt's first frame), with a host regression test.

### nikola-j — 2026-06-27

🛠️ **Owner verdict after device testing: blocks need an overhaul — not currently usable to build a game.** Confirmed the core blocker:

- `set {var} to {value}` — the value is a `SLOT_EXPR`, and editing it offers ONLY reporter blocks (btn/var/operators). **No number literal**, so `set score to 0` / `set lives to 3` / `set x to 50` are impossible. (The expr-menu docstring even claims "literal choices" it never adds.)
- `SLOT_NUMBER` only bumps +1 per tap — painful for real values.
- Scratch coverage: the *shapes/categories* mirror Scratch, but the thing that makes Scratch usable — typing a literal into a slot — is missing, so it looks like Scratch without being able to do "set score to 0".

Dispatched an overhaul: make expr slots hold an editable **literal** (Scratch-style oval) or a dropped reporter; reliable number entry; then **author a real tap game entirely in blocks** (ships as `system_carts/tap_game.kcart`) + a kid guide (`docs/blocks_tap_game.md`) + an honest Scratch-coverage writeup.

### nikola-j — 2026-06-27

✅ **Overhaul landed — blocks can now make a (simple) game.** On master.

- **Literal slots (the fix):** editing an expression slot opens a **number pad** by default (type a literal like `0`), with a **BLOCK** button to drop a reporter instead; the block chooser is also headed by a "123 type a number" row. So `set score to 0`, `set lives to 3`, `x > 100` all work now. Literals are sanitized to real ints/floats (no code injection) and compile bare.
- **Number entry** is typeable (no more dozens of +1 taps); `left` still nudges ±1.
- Added `touch_x`/`touch_y` reporters + `random` returns a whole number, so tap games can hit-test.
- **Proof: `system_carts/tap_game.kcart`** — a coin-tap game **authored entirely in `blocks.json`** (compiles byte-for-byte to its `main.py`, opens in the block editor as blocks). Guide: `docs/blocks_tap_game.md`.
- 458 tests.

### Honest Scratch-coverage assessment
The core Scratch interaction model is now present: hats, C-blocks, boolean/reporter ovals, and **the editable literal oval that also accepts a dropped block** (dragging is deliberately swapped for tap-nav on a small touch device). Categories map cleanly. Good enough for **single-screen, single-object, immediate-input games** (tap/whack, dodge-one, btn-movement) — the tap game proves it end to end.

**Still missing vs Scratch (deferred to the follow-up issue):** lists (no inventories/scoreboards/multi-enemy), custom blocks/procedures (no reuse), `repeat until`/`wait until`, and `mod`/`round`/`abs`/`<=`/`!=`. `forever` is a bounded in-frame loop (the per-frame update is the real loop) — a kid footgun. Lists + custom blocks are the two highest-leverage next additions.

Left OPEN for your on-device test (build the tap game from the guide; type a number into a set-var slot).

### nikola-j — 2026-06-27

✅ Verified on device (owner) — the literal **number pad** (`set score to 0` now works) and the blocks-authored **tap game** play on hardware, alongside the data-loss guard + variable naming from earlier. Closing the block-programming overhaul. Deeper expressiveness (lists, custom blocks, repeat-until) is tracked separately in #48.
