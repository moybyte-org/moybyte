# #85 — Scene as a fourth asset type — WYSIWYG placement editor + the missing game-object rung

- **State:** CLOSED
- **Labels:** maturity:spec, area:editor
- **Author:** nikola-j
- **Created:** 2026-07-13
- **Updated:** 2026-07-19
- **Closed:** 2026-07-19
- **URL:** https://github.com/moybyte-org/moybyte/issues/85

## Description

# Scene as a fourth asset type — WYSIWYG placement editor + the missing game-object rung

**Status:** OPEN — design settled (decision log §11), ready to build
**Relates to:** #57 (map editor), #29 / #48 (blocks + lists), #43 / #44 (sprite batch + engine decision), #47 (cart versioning), #22 / #42 (web-view authoring), #54 (scroll layers), #58 (the One), #39 (responsive editor layouts)

---

## 0. One line

Add a **scene** asset: a saved table of placed actors (sprite + position + tag),
authored WYSIWYG on the canvas, consumed at cart start. It is the placement surface
PICO-8/TIC-80 lack — and, together with actor-aware blocks (follow-up issue, §8), the
missing ladder rung that lets an *ordinary* 12-year-old make a multi-object game.

---

## 1. Why this matters more than "another asset" (the kid-floor analysis)

The honest audit of the current system: an unassisted from-scratch game today filters
for talented kids. The barrier is **not syntax** — blocks already cover it (lists,
for-each, repeat-until, mod/abs/min/max all shipped; the #48 body is stale, its
remaining gap is custom blocks/procedures). The barrier is that **the system has no
game-object abstraction**: the block vocabulary is `draw sprite {id} at x {x} y {y}`,
scalar variables, and lists of scalars. A coin-collector — the canonical first game —
requires a kid to independently invent parallel lists (`coin_xs`/`coin_ys`), index
bookkeeping, hand-rolled AABB collision out of `abs`/`and` blocks, and survive the
remove-while-iterating trap. That's an *abstraction* cliff, not a syntax one. Scratch's
magic was never drag-and-drop — it's that every sprite is an object with built-in x/y,
"touching?", and its own scripts; a Scratch kid never meets a display list.

The remix ladder we already shipped carries more weight than it looks — copy a seed
cart, retune `config.json`, repaint sprites, edit the map — a kid can *mod* without
talent today. But the jump from "tweaked someone's cart" to "my own game with several
moving things" is a cliff. The scene asset is the rung that closes it:

- **Scene** → objects get *existence* without code (place a player and ten tagged coins).
- **Actor-aware blocks** (follow-up, §8) → objects get *behavior* without a hand-written
  loop: the compiler emits `_update`/`_draw`; the kid states rules.
- Target: coin-collector in **~8 blocks** — *every frame → move player with buttons →
  for each coin: if touching player → remove it, change score by 1 → draw scene →
  write score.* Scratch-competitive, on our hardware, graduation intact (the generated
  loop is what graduation reveals later — a feature, not a leak).

---

## 2. The asset

Fourth member of the existing asset family. Same pattern throughout: an editor
authors data, the cart consumes it.

| Asset | Unit | Editor | Consumed by |
|---|---|---|---|
| Sprite sheet | 8×8 tile | paint (#4) | `spr(n, …)` |
| Tilemap | cell grid | map (#57) | `map(…)` |
| Paint image | MOY64 bitmap | paint app | `spr(img, …)` |
| **Scene** | **placed actor** | **placement (this issue)** | **`scene()` / `_init`** |

An **actor** row is small structured data, not a bitmap:

```
{ tag: "coin", tile: 0, x: 120, y: 96, flip: 0, flags: {…} }
```

- `tag` — string kind, the dispatch handle code/blocks branch on. **Tag-only, no
  behavior refs** (decided): the table stays pure data like `.moymap`/`.moygfx`;
  behavior lives in blocks/code that dispatch on the tag.
- `tile` — sheet index (or paint-image name) for the placement preview and default draw.
- `x, y` — **world-space** coordinates (decided, §7).
- `flip`, optional per-actor `flags` — kid-tunable extras, same spirit as `config.json`.

A scene is an ordered list of these. Order is the spawn order and the default draw
order (z-order = list order, send-to-front/back in the editor).

---

## 3. Storage & cart format

Lives in the `.moy` folder beside the other assets:

```text
my_cart.moy/
  manifest.json
  main.py
  sprites.moygfx
  map.moymap
  scenes/            # NEW — one or more named scenes
    main.moyscene
    level2.moyscene
  config.json
  pmem.json
```

- Plain compact JSON (small tables — unlike bitmaps, no compression needed). Atomic
  writes + undo-journal commits via the existing `Project.commit_*` pattern
  (`save_map` / `map.moymap` in `moy_carts.py` is the exact template).
- **Multiple scenes: format now, UX later** (decided). `scenes/` + manifest list +
  `load_scene(name)` cost ~nothing to support from day one; the editor ships managing
  only `main.moyscene`; a level-select/scene-picker UX is a separate follow-up.
- `manifest.json` gains `assets.scenes: ["main","level2"]` for the loader + store scan.
- **Versioning (#47):** scene edits bump the built-in `version` like any other content
  change; re-seed replaces stale built-ins, preserves `pmem`/`config`.

---

## 4. The editor

**Practically the map editor (#57) with an actor palette instead of a tile palette.**
Same gesture grammar, same grid, same shared-console home. Build order: extend the
existing map editor surface (`runtime/map_editor_ui.py` — palette/grid/gesture
machinery is all there), not a parallel tool. The genuinely new machinery is
object-select/move/delete and the inline tag/props row.

- **Palette:** sheet tiles + paint images. Select one → it's the active stamp.
- **Place:** tap canvas → actor appears. One actor per tap (vs #57's cell paint).
- **Select / move / delete:** tap an existing actor to select; drag to move; a delete
  action removes it. (New vs #57 — placement needs *object* select, not cell paint.)
- **Snap:** reuse the map grid as optional snap; free-pixel placement when snap off.
- **Tag / props:** selected actor exposes an inline field row (tag, flip, flags).
- **Undo:** shares the per-project journal.
- **Layers:** scene draws *over* the tilemap by default; z-order = list order, with
  send-to-front/back on the selected actor.
- **World viewport:** since coordinates are world-space (§7), the editor shows a
  viewport frame over a pannable world; screen-space carts just never pan.

Two constraints the current codebase imposes (not in the original draft):

1. The tab must be **system-domain responsive** (#39) — all six existing Editor tabs
   reflow to any panel/window size; a new tab can't be the one fixed-size holdout.
2. It slots into the `EditorApp` tab ladder (Config→Blocks→Code→Sprites→Map→**Scene**→Music),
   drawing its mode icon from the editable `IconSheet` per #46.

**Tiers.** Authoring lands on the One (keyboard + 7″) like every editor. Player/Zero
consume scenes natively and author them through the phone web view (#22/#42) — no tier
forks the format, only the presentation.

**Host==device.** Shared console code; same 320×240 pixels host and device. Placement
previews use the same `spr`/`map` path the runtime uses — what you place is what runs.

---

## 5. Runtime consumption — DECIDED: Variant A (data-only)

The original draft carried two variants; the fork is resolved.

**Variant A — data-only (scene feeds `_init`)** is the design. The cart reads the
table once and spawns whatever it wants; immediate mode unchanged:

```python
def _init():
    global actors
    actors = []
    for a in scene():                # iterate placed actors
        if a.tag == "coin":
            actors.append(Coin(a.x, a.y))
        elif a.tag == "player":
            player.x, player.y = a.x, a.y

def _update(): ...                   # cart owns every entity, as today
def _draw():   ...                   # cart draws every entity, as today
```

**Why not Variant B (retained native entity loop):** the engine B depends on does not
exist — #44 closed with the opposite verdict (*keep our own immediate-mode indexed
engine; the entity-framework-that-owns-the-loop model was explicitly declined*, it's
exactly why PixelRoot32 was rejected). B would be a large new C project that reopens a
recorded decision. A needs one read-only accessor, and the perf story for static
actors already shipped (`spr_batch` #43 + auto-native batching #63/#67).

**What B would have given, and how each loss is handled:**

| B's advantage | Verdict under A | Mitigation |
|---|---|---|
| Declarative no-loop floor (kid never writes `_update`) | **Recovered** | The floor moves into the **blocks compiler**, not a C engine: actor-aware blocks compile to a generated loop the kid never sees (§8 / follow-up issue). |
| Engine freebies (collision, z-sort, cull) kids hand-roll | **Mostly recovered** | `touching?` block + `remove actor` + z-order-by-list-order cover the blocks tier; the same helpers ship as plain **cart-API functions** (`touching(a,b)`, scene iteration/removal) so a kid who graduates to code calls what they used to click. Animation players deferred (a later "animate actor" block). |
| Per-entity work in C → high entity ceiling | **Deferred by design** | Compiled blocks are ordinary interpreter Python — 200 moving actors still hit the wall. Acceptable because (a) at kid scale (tens of actors) the #66 numbers are fine, frameskip is the shipped relief valve; (b) the block compiler is a **single choke point**: when a native bulk verb lands (batch touching-check / bulk actor step — the #44-sanctioned `spr_batch` pattern), the compiler swaps its emitted code and every blocks cart gets faster on next save, no kid ever knowing. Hand-written Python can't be upgraded that way; compiled blocks can. |
| Editor as full game-maker | **Softens as a side effect** | Placement editor + per-tag rule blocks *feels* like a game-maker; the editor itself only places. |

**The convergence stands:** the `.moyscene` table would also be the registration
payload for any future retained mode — same file, same editor. B stays a possible
future *consumer*, purely additive (`scene_spawn()` + `@on` on top of the shipped
asset), and choosing it later means consciously reopening #44.

---

## 6. API surface

Minimal, additive.

| call | does |
|---|---|
| `scene()` | iterate the active scene's actors (read-only rows: `tag,tile,x,y,flip,flags`) |
| `scene(name)` | iterate a named scene without loading it |
| `load_scene(name)` | set the active scene (returns its actors); resets on next `_init` |

Actor rows are plain read structs on the cart side. Writing back to a scene at runtime
is **out of scope** (scenes are authored data, not save state — that's `pmem.json`).
The kid-floor helpers (`touching(a,b)` etc.) land with the actor-blocks follow-up (§8)
as cart-API functions, so both tiers share them.

`scene()` is pure data with no drawing — it lives once in shared code, not per-backend.

---

## 7. Coordinate space — DECIDED: world-space

A placed actor's `x,y` is world-space; the editor shows a viewport frame over a
pannable world. Screen-space is the degenerate case (world == viewport). The plumbing
already exists: `camera(x,y)` is in the cart API and `draw_layer(layer, cam_x, cam_y)`
(#54) gives scrolled backdrops — scenes place actors into a scrolled world with no
second format later.

---

## 8. Blocks integration — the actor-blocks follow-up (own issue)

The pedagogical payoff of §1 is a **blocks-compiler work package, not a scene-format
one** — it gets its own issue, blocked on this one:

- New blocks over `scene()` rows: `for each {tag} actor`, `{actor} touching {actor/tag}?`,
  `move actor by/to`, `remove actor`, `draw scene`. Each compiles to plain Python — no
  retained engine, #44 stays closed.
- The cart-API mirrors (`touching(a,b)`, actor iteration/removal helpers) ship with it,
  so graduation doesn't strand the kid (§5 table, row 2).
- **Correction to #48's framing:** lists/for-each/repeat-until/operators already
  shipped; what scene-behavior-in-blocks actually needs is this actor vocabulary, not
  lists. #29's single-object tap game generalizes to N placed actors for free.
- Per-actor `tag` is the natural block dispatch ("for each `coin` …").
- Cheap fourth rung, same follow-up or its own: **starter templates** — the picker's
  ＋New offers top-down / platformer / tap-game skeletons (scene + blocks pre-wired)
  instead of only an empty cart.

Scene *authoring* (this issue) has no blocks dependency and ships first.

---

## 9. Permissions / safety

No new permission. A scene is local authored data under the existing `local_storage`
low-tier default (per the §13.2 permission model). No radio/network/file escalation.
Received carts carrying scenes follow the existing quarantine-until-accepted path.

---

## 10. Build order

Phased so each step lands testable value; the editor is the big lift, format + API
are small.

1. **Format + runtime** — `moy_carts` scan/load/save for `scenes/*.moyscene`
   (`save_map` pattern: atomic write + journal commit), manifest `assets.scenes`,
   #47 version-bump convention, `scene()`/`scene(name)`/`load_scene()` in shared code.
   Host tests only; unblocks everything.
2. **Placement editor** — extend `map_editor_ui.py` per §4 (object select/move/delete,
   tag/props row, world-viewport pan, responsive layout, tab-ladder slot).
3. **Seed cart + docs** — one built-in cart that reads `scene()` in `_init` and draws
   static decorations via the batch path, plus a `docs/moy_cart_api.md` section (kids
   copy the carts, the carts model the doc). This is the on-device verification vehicle.
4. **Deferred:** actor-blocks + helpers + templates (§8 follow-up issue), multi-scene
   editor UX, any native bulk verbs (when entity counts hurt), any Variant-B revisit.

Knock-on to not forget: the `.moyscene` loader also rides the device store scan and
the web-view / `gen_device_carts` asset paths, same as `.moymap` did — mechanical, but
it's the kind of thing that gets forgotten until a device cart mysteriously has no
actors.

---

## 11. Decision log

1. **Variant A vs B → A** (data-only; B's engine doesn't exist and #44 declined the
   engine-owns-the-loop model; losses mitigated per the §5 table — the declarative
   floor moves to the blocks compiler).
2. **Coordinate space → world-space** (`camera()`/`draw_layer` plumbing already exists;
   screen-space is the degenerate case).
3. **Behavior refs → tag-only** (table stays pure data; dispatch in blocks/code).
4. **Multiple scenes → format now, editor UX later.**

## Comments (4)

### nikola-j — 2026-07-16

## Stage 1 (format + runtime) landed on master — merge `ebf55a5` (2026-07-16)

Per §10's build order, the `.moyscene` asset exists end-to-end below the editor:

- **Store** (`moy_carts.py`): `load_scenes`/`save_scene`/`scene_names` on the `save_map` template (atomic writes, `scenes/` subfolder), manifest `assets.scenes` as the authoritative ordered set (element 0 = default active; stray on-disk files append sorted), wired through load/create/duplicate/`seed_builtins` (#47 preservation intact). One general fix rode along: journal snapshot names flatten a `/` so subfolder assets journal correctly while undo restores to the real relative path.
- **Shared runtime** (`widgets.Actor`/`widgets.Scenes`, staged to both boards): lazy-parsed, memoised, degrade-to-empty rows; `Project._build_scenes` + `commit_scene` (the `commit_map` mirror — Stage 2's persistence verb is already there); `Player.start` resets the active scene AND the parse cache each run, so neither a `load_scene()` switch nor an in-place row mutation leaks across re-runs.
- **API**: `scene()` / `scene(name)` / `load_scene(name)` bound identically by both backends' `make_api` (host == device, pure data, no drawing).
- **Tests**: `tests/test_scenes.py` (16) — round-trip, atomicity, manifest flow, journal+undo, running-cart semantics headless, graceful missing-scene paths.

**Still open here:** Stage 2 (the placement editor over `map_editor_ui.py`), Stage 3 (seed cart + docs), and the flagged knock-ons — threading scenes through the web-view / `gen_device_carts` asset-export paths, and (optional) a Lua-idiomatic wrapper if Lua carts should consume scenes.

### nikola-j — 2026-07-17

Two more Stage-1 pieces landed (`4815964`): (1) **Hop Quest (v8) is the first scene consumer** — the LEVEL string's C/G/S markers moved into `scenes/main.moyscene` (11 placed actors, world-space px), `_init` spawns from `scene()` with the string kept as readable fallback; this partly fronts §10 Stage 3's seed-cart step (a dedicated scene demo cart + the api-doc example already shipped in `99c32df`). (2) The flagged **`gen_device_carts` knock-on is closed** — the embedded device fallback carts now carry `scenes/` + the manifest order, so a device cart won't be mysteriously actor-less. Still open: Stage 2 (placement editor), the web-view asset path, the on-glass smoke.

### nikola-j — 2026-07-19

## Stage 2 (the WYSIWYG placement editor) landed on master — `c3d4fc8` (2026-07-19). #85's software scope is complete.

Per §10's build order, the placement editor ships as the seventh Editor tab — **Config → Blocks → Code → Sprites → Map → Scene → Music** — exactly the §4 design:

- **Core** (`runtime/editors_scene.py`, `SceneEditor` via the `editors` umbrella): placed-actor rows in the exact `.moyscene` shape; place / select-topmost / move / nudge / delete, **front/back z-order** (list order IS draw order, §2), **tag/flip props**, the **8px-grid SNAP toggle** (free-pixel when off), a world-px camera with content-driven extents; per-gesture undo/redo on the shared `editors_base` discipline (full-row-list snapshots — scenes are tens of tiny rows).
- **Surface** (`runtime/scene_editor_ui.py`, the `map_editor_ui` shape): **world-space with the game-viewport frame** (§7 as decided) — the tilemap draws as the backdrop (§4 "scene draws over the tilemap"), the yellow 320×240 frame shows what a non-panning cart sees, and every actor draws boxed so a blank tag-marker tile (Hop Quest's spawn/goal) stays visible. The tile palette reuses the map editor's exact geometry, and the gesture grammar is #37's: **tap empty = place, tap actor = select, drag actor = move, drag empty = pan** (place on release inside the tap dead-zone, so a pan never strays a stamp). TAG typing uses the wifi-password field pattern (ASCII text mode only while the field is focused). Zoom is 1×/2×/3× (the map editor's upscale-only rule). **System-domain responsive** (#39): frozen-baseline `SceneLayout` contract at 320×240/1×, reflows to any panel — and the windowed tier (#73/#58) got its per-window layout-context slot, so the Make window's Scene tab reflows like every other tab.
- **Live-edit semantics, the map tab's model:** every committed gesture syncs into the live `widgets.Scenes` (new `Scenes.put`), and **PLAY from the Scene tab re-starts the cart** — scenes are consumed once at `_init` (Variant A), so a resume would never re-read them; mirrors the blocks tab's re-run-on-leave. SAVE persists through the Stage-1 `Project.commit_scene` (atomic write + manifest registration + the durable undo journal); the bar's SAVE routes there via `save_current`.
- **Chrome:** a themeable 16×16 IconSheet `scene` slot (+ 12×12 glyph fallback), `_ICON_VERSION` → 4 so saved themes re-seed. Both boards' `build.sh` stage the two new shared modules (host == device).

**Two flagged knock-ons resolved:**

1. **Web-view asset path — verified a NON-issue, no threading needed.** The browser only caches the tilemap because `map()` draw commands replay browser-side; `scene()` is pure data consumed server-side at `_init`, so only ordinary `spr`/`rect` verbs ever reach the wire. Pinned by a pixel-identical cross-check (`test_crosscheck_scene_cart_and_placement_editor`) of the seeded scene cart AND the placement editor tab itself over the command transport.
2. **Stage-1 gap fixed en route:** `_reload_after_walk` never rebuilt `ws.scenes`, so a journal undo of a scene commit restored the file but left the live workspace stale. Now it rebuilds scenes (and the Scene tab) like sheet/tilemap.

**Tests:** `tests/test_scene_editor.py` (22 — core ops, both layout contracts, the full gesture grammar driven headlessly through the real Workstation, live-sync-to-next-PLAY, save + journal-walk restore, props typing, staging pins) + the web cross-check; 1340 host tests pass. Owner-visual smoke rendered on both tiers (320×240 fullscreen + the 1024×600 windowed Make window).

**Deliberate v1 scope (per the decision log):** the editor manages the cart's **default scene** (multi-scene UX = the deferred follow-up, decision 4); the props row edits **tag + flip** — per-actor `flags` stay format-supported, kid-greppable data (a key/value editor UI can ride the multi-scene follow-up if wanted).

**Residue, tracked elsewhere / riding along:**
- §8's actor-aware blocks follow-up is now filed as its own issue (blocked on this one, as §10 specified).
- The 5-minute **on-glass smoke** (open the Scene tab on the T-Deck, place/move/save, PLAY) rides the next flash session — shared-console code, byte-tested host==device.
- Optional spin-off if wanted: a Lua-idiomatic `scene()` wrapper (today the verb returns Python `Actor` rows, which Lua carts can't consume through the `moy_lua` trampoline's plain-value bridge).

Closing: §10 stages 1–3 + the knock-ons are done and the pedagogical §8 payoff has its own issue.

### nikola-j — 2026-07-19

Closed at Stage 2's landing (comment above): §10 stages 1–3 shipped, both knock-ons resolved, §8 filed as #109. The on-glass smoke rides the next flash session — reopen if it surfaces anything.
