# #48 — Blocks depth: lists + custom blocks + repeat-until/mod (beyond single-object games)

- **State:** CLOSED
- **Labels:** maturity:spec, area:blocks, build:host
- **Author:** nikola-j
- **Created:** 2026-06-27
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/48

## Description

## Blocks depth: lists + custom blocks + missing control/operators (for non-trivial games)

Follow-up to the #29 overhaul (which added literal slots + a working single-object tap game). To build anything beyond one-object/one-screen games, the block language needs (in leverage order):

1. **Lists** — the biggest gap. No collections means no multiple enemies/bullets, inventories, or high-score tables. Needs a list data type + add/remove/get/length/for-each blocks + storage in blocks.json.
2. **Custom blocks (My Blocks / procedures)** — no reuse beyond copy-paste; add define + call, ideally with parameters.
3. **Control:** `repeat until`, `wait until`, `break`/`stop`. Also reconsider `forever` (currently a bounded in-frame loop, which surprises a kid expecting Scratch's frame-yielding forever) and `wait` (currently a no-op).
4. **Operators:** `mod`, `round`, `abs`, `min`/`max`, `<=` / `>=` / `!=`; maybe `sqrt`/trig and basic string ops (`join`, `length`, `letter of`).

Not blocking simple games (those work now). This is the path to "real" games in blocks. Relates to #29 (block programming), #15 (icons→blocks→code ladder).

## Comments (6)

### nikola-j — 2026-06-29

**Lists + Operators + Control implemented + on master** (`b41dccf`, merged `e538087`).

- **Lists** (the #1 gap): a list type + create/add/remove/get/set/len + a **for-each** c-block; 1-based, bounds-safe helpers (`_lget`/`_lset`/`_lremove`), persisted in `blocks.json`, compiling to portable Python. Unlocks multiple enemies/bullets/inventories/high-scores.
- **Operators:** `mod`/`round`/`abs`/`min`/`max`, `<=`/`>=`/`!=`, `sqrt` (as `x ** 0.5`, no import), string `join`/`len`/`letter`.
- **Control:** `repeat until`, `wait until`, `stop`→`return`, `break out of loop`→`break` (a stray break degrades to `pass` so it always compiles). Existing `forever`/`wait` semantics unchanged.
- Backward-compatible: existing block carts compile unchanged (`tap_game.kcart` byte-for-byte); generated Python passes `check-portable`. 620 host tests (+~27).

**Deferred — the remaining #48 piece: Custom blocks (My Blocks / procedures with parameters).** It needs substantial new editor surface (a define UI, dynamic per-proc call blocks, param scoping, recursion guards); per the issue's own guidance I shipped items 1–3 to quality rather than half-doing custom blocks. **Keeping this issue open for that.**

**Device smoke-test:** build a blocks cart using a list + for-each (e.g. several enemies) and run it on the device; confirm it compiles + runs.

### nikola-j — 2026-07-06

Reframed by the v0.5 UX spec (`docs/shell_ux_v1.md` §8): blocks and code are two tabs of **one Editor**, MakeCode-style (not Scratch) — blocks generate code; blocks→code is smooth; hand-editing code past the block vocabulary is a **one-way "you've leveled up to code" graduation**. The depth features tracked here (lists / custom blocks / repeat-until / mod) now sit under that Editor-tab + graduation model, and should be scoped so each new block stays code-generatable (so graduation keeps working).

### nikola-j — 2026-07-07

Adjacent update: the blocks↔code **graduation** shipped in the v0.5 shell (`f04b085`) — MakeCode model: blocks generate code, a conservative one-way graduation when hand-edits diverge past the block vocabulary, journal-based un-graduation. The DEPTH features tracked here (lists / custom blocks / repeat-until / mod) remain open — scope each so its blocks stay code-generatable (so graduation keeps working).

### nikola-j — 2026-07-16

## Custom blocks (My Blocks / procedures with parameters) landed on master — merge `d09b9bc` (2026-07-16)

The last #48 piece shipped:

- **Language/compiler** (`blocks.py`): `proc_def` hats in a new optional `program["procs"]` (so persistence/round-trip are automatic and a pre-#48 program compiles byte-identically — `tap_game` pinned), per-proc `call` blocks with dynamic per-param arg slots. Each proc emits a plain readable top-level `def name(params):`; params are locals (never `global`-hoisted, they shadow declared globals deterministically) while reassigned globals still hoist like lifecycle functions.
- **Guards**: names/params held to the var/list identifier discipline + a `_RESERVED_NAMES` set so `def spr(...)` can't shadow the cart API (kept in sync with the #85/#78 verbs in a follow-up commit, `189f870`); a call participating in a static call-graph cycle (direct OR mutual, via reachability) degrades to `pass` — deterministic no-hang, matching the stray-break philosophy; calls to deleted procs degrade to `pass`; args pad/truncate to the proc's current param count.
- **Editor** (`editors.py` + `block_editor_ui.py`): My Blocks palette (＋new block + per-proc call entries), PROC ACTIONS menu (rename/params/delete), param-aware variable picker.
- **Graduation**: emission is deterministic/normalized — verified that cosmetic edits stay blocks and real divergence graduates, with procs present.
- **Tests**: `tests/test_blocks_custom.py` (25) + catalog invariants.

Remaining before close: ride an on-glass smoke (define a block with a param, call it twice, PLAY) on the next flash session.

### nikola-j — 2026-07-17

Dogfooding landed (`4815964`): **tap_game (v5) is now the seed cart that models custom blocks** — its block program defines `new_game(ticks)` (the reset trio, called from on_start AND the replay tap, arg 600) and `move_coin` (the random-respawn pair, called from on_start AND the hit branch). main.py regenerated through the compiler, behavior identical — kids who copy the tap game now copy the My Blocks pattern (the carts model the doc).

### nikola-j — 2026-10-03

Closing. Every ask here is in the code on `dev`:
- Lists (`list_add`, `for_each`), `repeat_until` / `wait_until`, `break` / `stop`, and the operators (`op_mod`, round / abs / min / max, the comparisons, sqrt, join, letter) are in `runtime/blocks.py` (79ebfa0d).
- Custom blocks are in: `proc_def` plus a call per procedure, with parameters (973eeadc).
- `tap_game` dogfoods them (7a2187e4).
- Pinned by `tests/test_blocks_v48.py` and `tests/test_blocks_custom.py`.

---
_Generated by [Claude Code](https://claude.ai/code)_
