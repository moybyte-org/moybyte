# #109 — Actor-aware blocks over scene() — for-each/touching/move/remove/draw-scene (#85 §8 follow-up)

- **State:** CLOSED
- **Labels:** maturity:spec, area:carts, area:blocks
- **Author:** nikola-j
- **Created:** 2026-07-19
- **Updated:** 2026-07-21
- **Closed:** 2026-07-21
- **URL:** https://github.com/moybyte-org/moybyte/issues/109

## Description

# Actor-aware blocks over `scene()` — the declarative floor that makes a coin-collector ~8 blocks

**Status:** OPEN — spec settled in #85 §8 (this is that follow-up issue, filed at #85's Stage-2 close)
**Blocked on:** nothing anymore — #85 shipped the scene asset (format + runtime Stage 1, placement editor Stage 2)
**Relates to:** #85 (scene asset), #48 (blocks depth — custom blocks shipped; this is the actor vocabulary its 2026-07-16 correction pointed at), #29 (blocks), #93 (blocks tracker), #95 (carts tracker)

## One line

New blocks over `scene()` rows — *for each {tag} actor*, *touching?*, *move/remove actor*, *draw scene* — each compiling to plain readable Python, so an ordinary kid states RULES and the compiler emits the `_update`/`_draw` loop they'd otherwise have to invent. The #85 §1 kid-floor analysis is the why: the barrier is the missing game-object abstraction, not syntax.

## The blocks (#85 §8, unchanged)

- `for each {tag} actor` (c-block; iterates the placed actors of a tag)
- `{actor} touching {actor/tag}?` (reporter — AABB over the 8px tile boxes)
- `move actor by {dx} {dy}` / `move actor to {x} {y}`
- `remove actor` (safe inside the for-each — the remove-while-iterating trap is the compiler's problem, never the kid's)
- `draw scene` (draws every remaining actor at its position, list order = z-order, flip respected)

All must stay **code-generatable** so #48's graduation model keeps working (a diverging hand-edit graduates; undo un-graduates). Emission goes through the same deterministic/normalized `blocks.py` path custom blocks use.

## The cart-API mirrors (ship together, so graduation doesn't strand anyone)

`touching(a, b)` + actor iteration/removal helpers as plain cart-API functions in both backends' `make_api` (host == device, pure data + the existing draw verbs) — a kid who graduates to code calls what they used to click. Document in `docs/moy_cart_api.md` beside the Scenes section.

## Target (the #85 §1 acceptance bar)

Coin-collector in ~8 blocks: *every frame → move player with buttons → for each coin: if touching player → remove it, change score by 1 → draw scene → write score.* Bit-stable compile (pin a golden), `check-portable`-clean output, existing block carts byte-identical.

## Perf note (#85 §5 table)

Compiled blocks are ordinary interpreter Python — fine at kid scale (tens of actors, #66), frameskip is the relief valve. The block compiler is the single choke point: if entity counts ever hurt, a native bulk verb (batch touching / bulk step, the #44-sanctioned `spr_batch` pattern) slots in behind the same emitted call and every blocks cart speeds up on next save.

## Cheap fourth rung (same package or its own): starter templates

The picker's ＋New offers top-down / platformer / tap-game skeletons (scene + blocks pre-wired) instead of only an empty cart — #85 §8's "cheap fourth rung".

## Comments (2)

### nikola-j — 2026-07-20

Implemented (local master, not yet pushed): the Actors block category (for-each/touching?/move-by/move-to/remove/draw-scene) compiling to deterministic Python; touching()/actors()/move_actor*/remove_actor/draw_scene cart verbs over a new widgets.SceneWorld in BOTH make_api backends; docs section beside Scenes; and a new block-authored seed cart coin_quest.moy (the #85 §1 coin-collector target) as the pinned golden + remix starter. 15 new tests + existing block goldens byte-identical. Deliberately left: the ＋New multi-template chooser UI (spec calls it an optional fourth rung) — recommend a follow-up issue.

### nikola-j — 2026-07-21

Shipped and pushed (5b295bd..c8ac21e): the Actors block category compiling to deterministic Python, the SceneWorld cart verbs in both backends, docs, and the block-authored coin_quest seed cart as golden + remix starter. The optional ＋New template-chooser UI (spec's 'cheap fourth rung') was deliberately not built — open a fresh issue if wanted.
