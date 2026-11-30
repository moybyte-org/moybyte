# #108 — OS file management: user files, a File Manager app, and one save/open flow (drawings first)

- **State:** CLOSED
- **Labels:** maturity:idea, area:apps, build:host
- **Author:** nikola-j
- **Created:** 2026-07-16
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/108

## Description

## The problem: user creations aren't files, and the OS pretends they don't exist

The console has grown into a real OS — a windowed desktop tier, system apps (Paint, Writer, Storybook, Calc), themes, wallpapers — but the things a kid MAKES in those apps don't exist as *things* anywhere. Today:

- A **Paint drawing** lives inside a hidden `My Art` wallpaper cart. There is exactly ONE of it — draw something new and the old drawing is gone unless it already escaped as a wallpaper or a game background. The flows out of Paint are bespoke verbs bolted onto the toolbar (WALL = become the wallpaper, GAME = a one-off picker that copies pixels into a project), not "save a file, then use the file."
- **Writer/Storybook documents** (#78) each own their private persistence.
- **Sound packs (#70), recordings, shared sprites (#18)** all face the same question and are each about to invent their own answer.

Every new creative surface re-solves storage, naming, and "how do I use this in my game" — and none of the results are visible, browsable, or manageable by the kid. You can't look at your drawings, keep three of them, rename one, or delete one. For a machine whose whole point is *ownership* of what you make, the creations being invisible singletons is a UX hole.

## The proposal: real files + a File Manager app + one save/open flow

**1. A user-files layer in the store (`moy_carts` growth, not a new subsystem).** A per-kind home for user creations on the same VFS/SD store the carts live on — e.g. `files/drawings/*.moygfx`, `files/docs/*`, `files/sounds/*` — with the store owning list/load/save/rename/delete/duplicate (the verbs `carts_store` already knows for projects). Names are kid-given; formats are the existing serializations (a drawing is already a `.moygfx` blob — `artwork.py` just needs to stop hiding it inside one wallpaper cart).

**2. A File Manager system app.** A window over that layer, in the app-API mold (`docs/app_api_v1.md`): browse by kind (Drawings / Documents / Sounds), thumbnail grid for drawings (the cover-thumb sidecar machinery from #86 applies directly), tap to open-in-the-owning-app, long-press/⋯ for rename / duplicate / delete (two-tap confirm, like the project picker). Pre-literate: icons + thumbnails first, names second.

**3. One save/open flow shared by the creative apps.** Paint (first customer): N/SAVE work on named drawing files (SAVE = save, SAVE AS on a new name), an OPEN affordance lists your drawings, and the WALL/GAME verbs become "use this file as…" actions on a file — so the same drawing can be the wallpaper AND a game background AND kept forever. A small shared file-picker widget (open/save-as dialogs) so Writer/Storybook/#70 recordings adopt the identical flow instead of inventing three more.

## Why now

- Paint's single-slot `My Art` is already surprising (drawing #2 silently destroys drawing #1).
- #78 (Desk Lab documents) and #70 (sound packs) are queued and will each need exactly this; building the layer once beats three bespoke stores.
- The windowed tier (#73/#58) makes a File Manager window natural, and the launcher's shelf/thumb machinery (#66/#86) already solved the expensive parts (thumbnails, LRU, sidecars).

## Scope notes / open questions

- Kind-homed folders vs one flat "My Stuff" — lean kind-homed under one visible root, so the File Manager's top level is three big friendly tiles, not a directory tree. No nested folders in v1.
- Migration: the existing `My Art` wallpaper cart becomes `files/drawings/my-art.moygfx` (the wallpaper keeps working — wallpaper-set records a reference or copies on set).
- The T-Deck fullscreen tier gets the same app as a fullscreen process (everything-is-a-process already handles that); only the window dressing differs.
- Quota/size guardrails on SD, and what "delete" means for a file currently in use as wallpaper/game background (reference-count vs copy-on-use — lean copy-on-use, it's simpler to explain to a kid).

Relates: #78 (Desk Lab docs), #70 (sound packs), #18 (shared sprites), #86 (thumb sidecars), #94 (config editor), #96 (apps tracker). First customer: Paint (`runtime/artwork.py`).

## Comments (7)

### nikola-j — 2026-07-20

## Design discussion outcome (2026-07-20) — the plan for v1

We surveyed how the systems kids know handle files (iOS/Android, macOS/Windows, TIC-80/PICO-8/Picotron) and settled the open questions. Guiding verdict: **desktop semantics, touch-era ergonomics** — teach the durable desktop concepts (named files, kinds have homes, one file manager, trash, open-with), drop the ceremony even desktops abandoned (manual save, Save As, extensions, deep trees). Full-iOS nameless galleries are refused deliberately: gallery-first mobile is exactly what produced the "students don't understand files" gap, and this machine's point is to close it.

### Decisions

**Two ontologies, one bridge.**
- **Cart assets stay TIC-80-style banks.** `sprites.moygfx` / `map.moymap` / `sounds.json` remain fixed per-cart singletons — the cartridge is self-contained and shareable by construction. No retro-pluralizing.
- **User files** live in a new visible root beside the carts dir: `files/<kind>/<name>.<ext>` — flat in v1, no nested folders. Real folders with real names on the FAT card: a kid who mounts the SD on a PC sees their stuff exactly where the File Manager said it was (that moment is itself the lesson — keep the FS honest, no database).
- **The bridge is copy-on-use, always** (one deliberate exception: recordings, below) — including wallpaper (copy-on-set). Rationale: shared carts (#99) stay self-contained, delete can never break anything, and it matches the prior kids already have (editing a photo doesn't change the wallpaper it became). Live references are rejected permanently, not deferred.

**Kinds (registry from day one: `{kind: dir, ext, folder_valued?}`):**
- `drawings/*.moyimg` (correction to the body: Paint's format is `.moyimg`; `.moygfx` is the sprite-sheet hex), `docs/*.moytext`, `tables/*.moysheet` — fall out of migration.
- `recordings/<name>/` (#70 — renamed from "sound packs": developer vocabulary; "my alphabet recording" is the kid model, and #70's cart verb should follow — `load_recording(name)`) is the first **folder-valued** kind (one item = one recorded set with its slots) — design the registry to allow item=folder now (macOS-bundle model), even though recordings ship later. Recordings are also the ONE deliberate exception to copy-on-use: a cart never contains clips — it codes against the slot contract and loads the family's recording by name at runtime, degrading gracefully when absent (#70's privacy rule: sharing shares the contract, never the clips).
- `music/*.moysong` — spec'd now, built when #110 needs the export.
- `sprites/*.moygfx` (migrating `shared.moygfx`, #18) — follow-up, not v1 (touches the sprite editor import flow).
- `trash/` — see below.

**UX rules:**
- **Autosave, no SAVE/SAVE AS.** Creations persist continuously (the editor's idle-debounce commit pattern); NEW implicitly keeps the old one. The one explicit verb is **Duplicate**.
- **Auto-names, always visible, renameable everywhere.** `drawing-3` style; shown under every thumbnail (names are identity — the load-bearing desktop concept). Writer uses the Google-Docs "Untitled document" nudge: pushes titling gently, never requires it. Paint stays fully auto-named.
- **File Manager = gallery, not explorer.** Kind tiles → thumbnail grid (the #86 cover-thumb sidecar machinery applies verbatim), newest first, tap = open in owning app, ⋯ = rename/duplicate/delete + item actions. One breadcrumb row ("Files ▸ Drawings") plants "things live in places" cheaply. No paths, no extensions, no tree in v1; nested folders are a later opt-in graduation (same ladder philosophy as blocks→code).
- **Delete = move to `files/trash/` with restore**, auto-emptied after N days / on quota pressure — not confirm dialogs (confirms train click-through; trash trains recovery; and trash is desktop-canonical anyway). The project picker's two-tap delete for carts stays as-is.
- **Reuse is a system-owned item-action sheet** ("set as wallpaper", "put in a game", later "send to a friend" #99) — the share-sheet framing. Paint's WALL/GAME toolbar verbs become invocations of that sheet. Under the hood these are the existing #78 attach verbs (`save_image` / attach-table / attach-doc).

**Phase 2 — provenance stamps (logged so it isn't reinvented bespoke):** a copy gains optional `src: "drawings/dragon"` + a content signature in its JSON blob (the `cover_sig` stamp pattern from #86). Pure metadata, never resolved at runtime; enables two pull-based affordances: the game editor shows "your drawing changed → UPDATE" (one-tap re-copy; stale/deleted source ⇒ the affordance just never appears), and the File Manager ⋯ sheet lists "used in: wallpaper, Hop Quest" with a "send again" action. This upgrades re-send-by-hand to one-tap sync without ever becoming a reference system.

**Cart asset reuse — the files layer is the interchange hub, both directions, always by copy:** editors grow a "send to Files" item action (sprite sheet/selection → `files/sprites/*.moygfx`, tracker tune → `files/music/*.moysong`), and the file picker imports from Files into any project (the same attach verbs as drawings). This **subsumes #18**: `shared.moygfx` becomes just another file in `files/sprites/`, and cross-cart sprite sharing stops being a special mechanism. Provenance stamps apply unchanged (an imported sheet can offer UPDATE when its source changed). Later UX sugar, explicitly out of v1: a "from my projects" source inside the picker (still a copy under the hood) — v1 routes everything through Files so the library stays visible and the mental model singular.

**Multiplicity per kind (clarified):** document-kinds are named-many inside a cart already (`images/`, `scenes/`, `tables/`, `docs/` — importing from Files adds a file); bank-kinds stay one-per-cart with plurality INSIDE the bank (sprite sheet, map, sfx/music slots) — importing sprites/tunes from Files **merges into the bank** ("paste into my sheet," pick the destination region / append a slot), so `spr(id)`/`music(n)` keep one namespace and the bounded bank stays a fantasy-console feature; recordings are used-by-name, never contained (above).

**Windowed-tier follow-up:** drag a file out of the File Manager window onto an editor window = copy-on-use — the desktop interaction par excellence (Picotron precedent), and the P4 "Desktop look" tier's natural next lesson after windows/taskbar/wallpaper.

**Mechanics:** `moy_carts` growth as proposed — store verbs `list/load/save/rename/duplicate/delete` per kind, all writes via `moy_fs._write_atomic`, thumbs via the #86 sidecars, device writes `with_sd_live` between frames, P4 root `/moy/files` (safe from the frozen-module-shadowing trap). Migration: `artwork.moyimg` → `files/drawings/`, Writer's `notes.json` → named docs.

**v1 scope:** Paint first, but the **shared file-picker widget is the piece to over-build** — every later kind (Writer, Sheets, #70, #110) adopts it verbatim. (It is, quietly, an Open dialog in icon view — the skill transfers to real OSes on its own.)

### nikola-j — 2026-07-20

## v1 BUILT (2026-07-20) — store layer + Files app + Paint on named files

The v1 scope from the design comment above is implemented on the host (uncommitted working tree; device staging wired, on-glass verification pending). 1363 tests green, end-to-end pointer-driven tour verified on both tiers (320×240 fullscreen + 1024×600 windowed).

**Store layer (`runtime/moy_carts.py`):** the `FILE_KINDS` registry ({ext, folder_valued, auto-name base} — drawings/docs/tables/sprites/music + folder-valued `recordings/`), `files/<kind>/` beside the carts dir (`/moy/files` shape on device via the existing `_sibling_path`), verbs `list_files` (newest-first) / `load_file` / `save_file` (atomic, slug-named) / `new_file_name` (`drawing_1`, gap-filling) / `rename_file` (slug + unique-ify, garbage titles no-op) / `duplicate_file` (`name_2`, `name_3`, deep-copies folder items) / `delete_file` → `files/trash/<kind>/` (restorable; count-pruned at 50 — no wall-clock retention because the device RTC may be unset) / `trash_list` / `restore_file` / `empty_trash`, and the one-shot `migrate_user_files` (`artwork.moyimg` → `files/drawings/my_art.moyimg`; the drawings dir's existence is the migrated marker; the legacy file stays — it now backs the wallpaper copy). `tests/test_user_files.py` (14 tests).

**Shared picker (`runtime/file_widgets.py`):** `FileGridView` — the pageable thumbnail grid (thumbs first, names ALWAYS under them, newest first, no paths/extensions; LRU thumb cache; trackball nav + tap select/pick) used by both the Files app and Paint's OPEN mode, per the "over-build the picker" call.

**Files app (`runtime/files_app.py` + `system_carts/files.moy`):** kind tiles (DRAWINGS always; other kinds appear once they have content) + a TRASH tile with count → breadcrumb ("FILES > DRAWINGS") → gallery grid → selection action bar OPEN / NAME / COPY / WALL / GAME / DEL. NAME is the optional rename (typed-key flow, `text_mode=True`); DEL goes to the restorable trash (tap a trash row = restore, EMPTY chip = empty); WALL/GAME call the ArtworkService copy verbs. Registered as the seventh system app (launcher tile between Sheets and WiFi on device).

**Paint rework (`runtime/artwork.py`):** drawings are named user files. `ArtworkService` gained `doc_name`/`open_named`/`new_doc` + a persisted `system.json` `paint_doc` pointer; `load()` runs the migration and resolves pointer→newest→fresh (a pointer at a trashed file opens a fresh canvas — delete can never break Paint); `save()` writes the named file only. **SAVE button → OPEN** (the shared grid); **autosave** on a 2.5s idle debounce (+ before every mode switch/verb); **N = new drawing, the old one keeps its file** (fresh auto-name assigned eagerly, written on first change — untouched canvases never litter the gallery); the GAME/DESKTOP size preset also starts a new file. **Wallpaper is copy-on-set:** `set_wallpaper(name)` snapshots the file's pixels into `artwork.moyimg` (now the wallpaper-copy store — `sync_wallpaper`'s re-seed-proof restore is unchanged) + My Art's `bg`; editing the drawing afterwards changes nothing until it's sent again. `attach(index, name)` copies into a project's `images/bg`; system-app identities (Files/Calc/Writer/…) are no longer offered as GAME targets.

**Also:** staged `file_widgets.py`/`files_app.py` in both boards' `build.sh`; `files` added to `gen_device_carts.CART_ORDER` + the seed-parity map; CLAUDE.md orientation updated; `tests/test_files_app.py` (9 tests) covers the gallery verbs, copy-on-use ("editing afterwards changes nothing"), the delete-open-drawing safety, migration surfacing, Paint's picker + autosave, and the identity gate.

**Not in this pass (open tail):** on-glass verification on both boards (SD write cadence, thumb decode cost — the #86 sidecar machinery is the ready lever if grids feel slow on device); Writer/Sheets migrating to named files via the same picker; provenance stamps (phase 2 above); drag-and-drop on the windowed tier; `files/sprites/`+`files/music/` producers (#18/#110 export flows — kinds exist, nothing writes them yet).

### nikola-j — 2026-07-20

v1 committed + pushed: `d77976e` (the store layer, Files app, shared FileGridView picker, Paint on named drawings with autosave + copy-on-use publishing, migration, build staging, 23 new tests). Remaining tail unchanged from the build log above: on-glass verify on both boards, Writer/Sheets adoption of named files, phase-2 provenance stamps, sprites/music export producers (#18/#110).

### nikola-j — 2026-07-20

Remaining tail implemented (local master, not yet pushed): Writer + Sheets rewritten onto named user files (files/docs/*.moytext, files/tables/*.moysheet) through the shared FileGridView picker with idle-debounce autosave, rename, trash + one-shot migrations; phase-2 provenance (src:+content sig stamped on copy-on-use, Files USE → 'USED IN' list with stale * + one-tap re-send; artwork attach/wallpaper stamp); and the files/sprites/ export producer (FILE button in the sprite editor → sheet hex to files/sprites/). table()/text() read the same blobs unchanged. ~50 new/updated tests. Skipped per owner scope: the music export producer. Still open from the issue: windowed drag-a-file-out copy-on-use.

### nikola-j — 2026-08-02

## The two open on-glass questions have code-level answers — no bench session needed to predict them

The tail here read "on-glass verification on both boards (SD write cadence, thumb decode cost)". Both turn out to be answerable from the tree, and one of them is a **real defect, not a maybe**.

### 1. SD write cadence — this is #154, same mechanism

`save_file()` (`moy_carts.py:1667`) persists through **`_write_atomic`**, which is exactly the path #154 measured on P4 glass: five metadata ops per save (write `.tmp`, stat, remove `.bak`, rename `path→.bak`, rename `.tmp→path`) for **~800ms**, essentially independent of payload size — the same bytes written in place cost ~50ms. The `.history` sidecar append is O(1) and rides the same debounce, so it isn't the cost.

The one mercy is that Paint's autosave is on an **idle debounce**, so it fires after the kid stops drawing rather than mid-stroke — less visible than #154's tab-switch case, but the same ~800ms stall and the same fix. **Not a separate investigation:** #154's lever 1 (defer to idle + hard-commit on exit paths, the `pmem` contract from #66) and lever 2 (a cheaper write) cover user files the moment they cover cart assets. Cross-referencing rather than duplicating.

### 2. Thumb decode — this one is a genuine gap, and it's the one #155 already solved elsewhere

`FileGridView._thumb()` (`file_widgets.py:148`) calls **`moy_image.decode_moyimg`**, and that function is a flat interpreted RLE loop:

```python
for i in range(0, len(packed), 2):
    out.extend(bytes((value,)) * count)
```

No `moy_gfx.decode_runs`. No resumable stepping. No frame budget. It runs to completion **inside `draw()`**.

Compare the cover path, which had the identical problem: `console.py` picks up the native `decode_runs` + `crop_index` when the build has them, and wraps the whole thing in `_CoverJob`, a resumable state machine — because, per its own docstring, *"decoding a 320x240 RLE cover + cover-cropping it in one go measured **0.5-1.7s per cover on the T-Deck** (#66) -- one frozen frame per cover."* That's what #155 was.

Paint drawings are the same order of size (320×240 baseline, `MAX_W/MAX_H` 512×300), so the prediction is direct: **opening the Files app on `drawings`, or Paint's OPEN picker, with a page of saved drawings should stall the T-Deck hard on first open** — roughly per-drawing, synchronously, in a draw call. The `THUMB_CACHE_MAX = 24` cache makes the *second* open fine, and `forget()` drops entries on any content write, so an autosave re-pays for that drawing.

**The fix already exists and is proven** — point `decode_moyimg` at `moy_gfx.decode_runs` the way `console.py` does, and if that isn't enough, `_CoverJob`'s resumable stepping is the second half. This is a port of #155's work to the #108 surface, not new engineering.

### What that means for this issue

Keeping it open rather than closing on "verified": the verification question it was waiting on has a concrete **negative** answer, and closing would bury it. Sharpened remaining tail:

- [ ] Port #155's native `decode_runs` (and, if needed, resumable stepping) to `moy_image.decode_moyimg` for the Files/Paint thumbnail grid
- [ ] User-file writes inherit #154's fix — no separate work, just don't forget the surface
- [ ] Windowed drag-a-file-out copy-on-use (unchanged, host-side)

### nikola-j — 2026-08-25

**User files now SYNC** (branch `wasm-sync`, merged to `dev`). The #108 files layer (drawings/docs/tables/sprites/songs) rides the same 3.4 protocol as carts, as a second root: `GET /files.json` pulls it, a `{"v":2,"root":"files"}` batch pushes it back, per-file LWW. `.history/` and `trash/` stay home in both directions (the kind allowlist keeps them there), and an old board flashed before this REFUSES a files batch (the v2 bump) rather than misapplying `drawings/…` into its carts store. Since the root-registry refactor, files also persist in the browser's OPFS in site mode.

**Leftover (minor):** the Files app scans its kinds on open, so a files batch landing while its grid is already open leaves stale thumbnails until reopen — no shelf rescan fires for files by design (the launcher renders no drawings). Not worth an invalidation mechanism today; noted so it is not a surprise.

### nikola-j — 2026-10-03

Closing. File management shipped:
- **The store and the app:** the `files/<kind>/` store with auto-names (`runtime/moy_files.py`), the Files app (`runtime/files_app.py`, `system_carts/files.moy`) and the shared picker (`runtime/file_widgets.py`) (63f5b89a, 0b4ffa75).
- **File operations:** rename, duplicate, trash / restore / empty, provenance stamps, and copy-on-use with the USED IN list (`runtime/moy_file_ops.py`, e3480576).
- **Producers and sync:** Paint on named drawings with autosave, the sprite export producer, and drawings over the sync RPC (6db97d93).
- Pinned by `tests/test_user_files.py`, `tests/test_files_app.py` and the file-grid tests.

Not built: dragging a file out of the Files window onto an editor window (copy-on-use on the windowed tier). Writer and Sheets are gone (Notes is the one text app and a document is a plain `.md`, 9acef348), so their adoption items no longer apply.

---
_Generated by [Claude Code](https://claude.ai/code)_
