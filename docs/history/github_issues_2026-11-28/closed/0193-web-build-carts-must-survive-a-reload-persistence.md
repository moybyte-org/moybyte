# #193 — Web build: carts must survive a reload (persistence + .moy import/export)

- **State:** CLOSED
- **Labels:** maturity:spec, area:carts, area:webview, build:host
- **Author:** nikola-j
- **Created:** 2026-08-12
- **Updated:** 2026-08-25
- **Closed:** 2026-08-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/193

## Description

# Web build: carts must survive a reload (persistence + `.moy` import/export)

**Status:** OPEN — spec. Blocks #194 (p8 drag-import).
**Relates to:** #151 (the wasm runner it builds on), #192 §3.4 (the wasm head), #108 (the user-files layer this mirrors)

## One line

The browser build already boots the **whole** console with authoring on — and loses everything on refresh, because its VFS is in memory. Back the store with real browser storage and give it `.moy` import/export.

## Why this one first

`firmware/web_runner/` is the only tier where authoring needs no toolchain at all: no venv, no flash, no board. `web_boot.py:300` already states the intent —

> AUTHORING IS ON, BOTH TIERS (owner call): the browser build is the whole console, not the player-only runner #151 originally scoped — the Make tile and the editors are the point.

— and the next line is the whole defect:

> Nothing persists across a reload (the VFS is in-memory), which the page says out loud.

Saying it out loud is honest, but it makes the tier unusable for anything longer than one sitting. Everything else we might build on the web tier (#194, and the browser leg of #122) is pointless until a cart survives a refresh.

## Shape

- **Persist the carts root.** IndexedDB or OPFS behind the same `moy_carts` store API the other tiers use — the store is already the single seam (`scan`/`load`/`save_*`/`create`/`duplicate`/`delete`), so this should be a backend swap, not a store rewrite.
- **The journal comes along.** #111's `journal.jsonl` + snapshots + the per-file cursor map are what make undo/redo work; persisting the cart but not its journal would silently give the web tier a different undo model from the boards.
- **Export a cart** as a `.moy` folder (zipped) — the same layout the boards and the host read, so a cart authored in the browser flashes onto a board with no conversion.
- **Import the same zip** back, with the existing create/duplicate naming rules.
- **Quota is finite and the failure must not be silent.** Browser storage can be evicted; a "storage is full / this browser evicted your carts" path needs to exist, and export is the mitigation.

## Non-goals

- No accounts, no server, no upload. Everything stays client-side — this is local persistence, not sharing (that's #122's family).
- No cross-device sync.

## Done when

- Make a cart in the browser, refresh, it is still there, with its undo history.
- Export it, import it into a second browser profile, it plays and edits identically.
- `pageshot.mjs` / `browsershot.mjs` scenarios cover create → reload → still-there, and the eviction path.

## Comments (2)

### nikola-j — 2026-08-25

**Mode-1 persistence landed** (branch `wasm-sync`): a cart made in the browser on a static host survives the reload — kept in **OPFS** (`firmware/web_runner/moy_store.mjs`), the plan §9 substrate question closed by measurement (first-visit seed 89 files/184ms, reload read-back 71ms, one commit applied in 9ms). The sync watcher is the persistence engine: the same commit-shaped batches the board push ships are applied into OPFS in site mode, so there is one change-detection body for both worlds. Export/import shipped with it — a cart zips out of the live VFS and the same bytes re-import under the store's duplicate name (`new_cart_2.moy`), all proven in real headless Chrome including create → reload → still-there and the zip round trip surviving its own reload.

Mode detection per host class: a board (or the dev twin) answers `GET /sync` → board mode, zero local storage; an *older* board that 404s the GET is still caught by an empty-batch POST, so no edit strands in the browser; a static host → site mode; no usable OPFS → in-memory and the page says out loud that nothing will survive.

Two follow-ups already decided by the owner (2026-08-25), being built next: **the journal lives with the store of record** (the device journals sync pushes, so on-glass undo sees browser commits; in site mode the journal persists into OPFS — closing this issue's "with its undo history"), and **the pin gates everything** (reads included; the page prompts when it arrives without `?pin=`).

#194's browser p8 convert is confirmed feasible (the vendored converter compiles to ~5KB; the missing `zlib` closes with a 4-line shim over the built-in `deflate`, verified inflating a real blob in the wasm VM) — two traps recorded in the investigation: opt=3 freezing strips its assert-based PNG validation, and the cart-folder writer half is not vendored.

### nikola-j — 2026-08-25

**DONE.** Mode-1 browser persistence shipped and is verified in real headless Chrome (branch `wasm-sync`, merged to `dev`).

Against the issue's "done when":
- **Make a cart in the browser, refresh, still there, with its undo history** — yes. Carts persist to **OPFS** (`firmware/web_runner/moy_store.mjs`; the plan §9 substrate question closed by measurement: seed 89 files/184ms, reload read-back 71ms, a commit 9ms). The undo history comes with it: the journal lives with the store of record, so in site mode it persists into OPFS (`skip_keep_journal`), and on a board the receiver journals the pushes.
- **Export/import a `.moy`, plays and edits identically** — yes, a dependency-free stored/deflate zip in and out; round-trips onto a board store.
- **Scenarios cover create → reload → still-there, and eviction** — `tests/test_web_persist_e2e.py` (env-gated `MOYBYTE_WEB_E2E`), plus the no-OPFS path says so out loud ("work will NOT survive a reload").

Since the root-registry refactor, **user files (drawings/docs/…) persist in site mode too**, not just carts.

Not part of this issue: p8 drag-import is **#194** (feasibility now confirmed there); accounts/sync/cloud remain out of scope by the owner's call.
