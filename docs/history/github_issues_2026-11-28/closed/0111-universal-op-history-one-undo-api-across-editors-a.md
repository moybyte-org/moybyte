# #111 — Universal op-history: one undo API across editors and Desk Lab apps (keyframe + ops journal)

- **State:** CLOSED
- **Labels:** maturity:spec, area:apps, area:editor
- **Author:** nikola-j
- **Created:** 2026-07-21
- **Updated:** 2026-07-21
- **Closed:** 2026-07-21
- **URL:** https://github.com/moybyte-org/moybyte/issues/111

## Description

## Problem
Undo exists at two visible levels today: in-RAM stroke stacks inside the paint/map cores, and the per-project commit journal (full-file snapshots on the idle debounce) behind the #88 bar icons — two similar-looking button pairs that undo different amounts. Meanwhile Writer and Sheets (named user files since #108) have NO undo at all: the autosave debounce silently overwrites.

## Decision (owner, 2026-07-21)
Unify on a **keyframe + ops** journal. Keep today's flush cadence and snapshot keyframes exactly as-is — the SD lesson (pmem, #66) is that per-event writes cost 81–130ms regardless of size, so nothing writes per-stroke — but embed the **batched fine-grained ops since the previous commit** inside each commit. One visible undo pair per surface; walking it crosses the stroke→commit boundary transparently. Paint/map drop their local toolbar undo buttons (frees two slots in the 320px rows).

## Shared contract — `runtime/op_history.py`
- `History` (one per open document): `record(op)` (in-RAM push, clears redo, no I/O), `undo()`/`redo()`, `can_undo()`/`can_redo()`, `flush()` → pending batch for the persistence adapter at commit time.
- Each editor supplies an **OpCodec**: `apply(doc, op)` + preferably `invert(doc, op)` (paint: pre-image spans; sheets: old cell value; writer: deleted/inserted text) — replay-from-keyframe is the fallback when invert is impractical.
- Ops are small JSON-able tuples/dicts (ints/strings only — MicroPython-safe, frozen on device).
- Granularity: paint = stroke/fill/paste/transform; map = stroke/paste/resize; sheets = cell commit, row/col ops; writer = typing burst (chunk on pause/punctuation), delete burst. Code/blocks stay commit-level behind the same `History` facade (ops optional later).
- Caps: ≤256 ops per segment forces a keyframe; existing pruning policies apply.

## Persistence adapters
1. **Project commits** (Editor tabs): the `journal.jsonl` commit line gains an additive `"ops": [...]` field. Old journals load unchanged (readers ignore unknown keys); snapshots remain the source of truth; graduation untouched. Undo past the in-RAM stack = load prev snapshot + replay its segment.
2. **User files** (Desk Lab): sidecar history at `files/.history/<kind>/<name>.jsonl` (keyframe + segments, flushed on the same #108 autosave debounce, pruned to last N segments). rename/duplicate/trash move/copy/drop the sidecar with the file.

## Surfaces
- The #88 bar undo/redo icons become THE undo: they route to the focused document's `History` (Editor tabs via `Project`; Desk Lab apps register their hub while focused). `ws.can_undo/can_redo` consult it for the dimmed state.
- Writer/Sheets place the same shared undo pair in their app toolbar row.
- Paint/map local undo buttons removed once wired.

## Phasing
1. Core `op_history.py` + both adapters + tests.
2. Paint + Map (codecs, bar delegation, toolbar slim).
3. Writer + Sheets (codecs + toolbar pair).
4. (later) code/blocks fine-grained ops, scene/music codecs.

## Comments (6)

### nikola-j — 2026-07-21

Addendum (owner): **remove SAVE — the button and the concept.** With commits on idle-debounce/tab-leave/PLAY and op-history as the safety net, explicit save is ceremony. Scope: drop the Editor bar SAVE icon and the paint surface's SAVE button (CLOSE stays); audit every editor/app exit path (tab switch, PROJECTS, window X, workspace swap, cart run, crash capture) to guarantee a hard commit/flush — nothing may rely on the user having pressed SAVE. Rider to phase 2.

### nikola-j — 2026-07-21

All four phases shipped (local master, not pushed). Core: runtime/op_history.py (History/OpCodec, invert-preferred with replay fallback, segment cap, optional max_undo ring) + additive journal `ops` field + files/.history/ sidecars that follow rename/duplicate/trash. SAVE is gone (bar icon, paint, map) and the commit-on-exit audit closed FIVE silent data-loss paths (tab switch, PLAY, workspace swap, HOME, window-X) with regression tests. Paint/map: pre-image-span codecs, local undo buttons dropped, the #88 bar pair is now THE undo — in-RAM strokes first, then commit steps (clean boundary; commits re-baseline so no double-counting). Writer: typing-burst diff ops (undo closes a live burst, so Ctrl+Z works mid-typing), toolbar pair, undo survives reopen via History.seed over the sidecar. Sheets: cell ops with free formula recompute, CLEAR is undoable, pair lives in the formula row (toolbar was full at 320px). Full suite 1574 passed. Remaining (phase 4, later): fine-grained ops for code/blocks, scene/music codecs.

### nikola-j — 2026-07-21

Phase 4 shipped (local master, not pushed): EVERY Editor tab is now on the unified undo. Code: typing-burst diff ops (burst closes on debounce/Enter/undo-press; Ctrl+Z rerouted through the unified path; the shared TextEditCodec was factored into op_history.py and Writer now uses it too); graduation verified undisturbed. Blocks: whole-tree before/after ops with a lazy seal (a graduated cart's read-only Blocks tab deliberately has no History — the bar falls straight to the journal walk that can un-graduate). Scene: typed place/move/remove/tag/flip/z ops, bar undo re-syncs ws.scenes so a running playtest reflects it. Music: before/after snapshots of the active SFX/track at each mutation. Config: field old/new ops from both the stepper and choice-taps (CART INFO title/author stays manifest-side, outside history). Routing is a per-tab registry (Project._HISTORY_TABS / history_for) — one line per future surface. Full suite 1591 passed. Cart-facing undo is spun out as #112 (pending decision).

### nikola-j — 2026-07-21

Owner decision (2026-07-21): the journal fallback walk must be scoped to the ACTIVE TAB, not project-wide. The shipped #88 model (one global cursor) makes bar undo/redo walk the project's newest commit regardless of tab — observed symptom: a lit REDO in editors the kid never touched after an undo elsewhere, and a cross-tab walk would otherwise have to move the user to the changed editor (rejected). Direction: per-file cursors ({file: seq} cursor map, tolerant migration from the old single seq), a tab→file-set mapping (blocks walks blocks.json+main.py in step), per-file redo-tail truncation on commit, per-tab dim state. Graduation unaffected (its riders live on code-file commits, which only code/blocks-tab walks reach).

### nikola-j — 2026-07-21

Per-tab scoping shipped (local master): cursor.json is now a per-file map (tolerant migration from the old single seq; torn-write ordering preserved), the walk verbs take a files filter, commits truncate only their own file's redo tail, and the console passes the active tab's file set (code/blocks map to the cart's real main incl. lua). The reported symptom is pinned by test: undo on the code tab leaves the map tab's REDO dark. Notable finding while wiring blocks: blocks.json is NOT journaled today — block saves write blocks.json+main.py straight to disk and only main.py rides the journal, so blocks history across sessions is main.py-mediated only (in-RAM ops cover the live session). If cross-session blocks-shape undo ever matters, journaling blocks.json is the follow-up. Full suite 1601 passed.

### nikola-j — 2026-07-21

Shipped end-to-end and owner-verified on the webview: core (History/OpCodec, keyframe+ops), SAVE removed with the five exit-path data-loss gaps closed, every Editor tab + Writer/Sheets on the one bar undo, journal walk + redo dim scoped per-tab via per-file cursors, bar-cache dim-state fix, dirty star removed. Pushed as 5b295bd..c8ac21e. Follow-ups spun out: #112 (cart-facing undo, pending decision) and the noted blocks.json-journaling gap if cross-session block-shape undo ever matters.
