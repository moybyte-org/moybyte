# #95 — [tracker] Carts & runtimes — the .moy format, cart API, runtimes

- **State:** OPEN
- **Labels:** tracker, maturity:hardened, area:carts
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/95

## Description

**Living tracker** for the `.moy` cart format, the indexed-canvas cart drawing API, and the cart runtimes, as a console runs them. Read `docs/moy_cart_api.md` for the API. The cart-author side (the verb table, libmoy, the bindings, conformance) lives in moy-spec (owner, 2026-09-26).

**Maturity:** ⑥ hardened. Carts run on the host, on every console board and in the browser, and every draw verb is native. Lua is the second cart language (#67); compiled (wasm) carts are their own tier (#158).

**Known gaps / wishlist** (add freely):
- [x] Lua as a second cart type (#67, closed)
- [x] Scroll engine: pre-rendered background + window-copy for 60fps scrollers (#54, closed)
- [x] Reconcile the TIC-80-compatible-API direction with the shipped API (#11, closed)
- [x] More seed games: Harpoon Pop shipped (#79, closed)
- [ ] Crash-loop guard for kid content (#160). Apps and the wallpaper are guarded (18215217); only the launcher's broken-cart badge is left.
- [ ] More seed carts and console features (#226)

**Member issues:** nested below.

## Comments (3)

### nikola-j — 2026-07-17

Tracker update (2026-07-17): two cart-format/API additions on master — (1) **the scene asset, #85 Stage 1** (merge `ebf55a5`): `scenes/*.moyscene` placed-actor tables + manifest `assets.scenes` + the `scene()`/`scene(name)`/`load_scene()` cart verbs, host==device via `widgets.Scenes`; placement editor = Stage 2, still open. (2) **Desk Lab interop, #78** (merge `05e8cad`): `table(name)`/`text(name)` read `tables/*.moysheet` + `docs/*.moytext` from the cart folder, degrade-to-[]. Both documented in `docs/moy_cart_api.md`; both ride the normal load/save/create/duplicate/seed store flow. Blocks reserved-name set updated so procs can't shadow the new verbs (`189f870`).

### nikola-j — 2026-09-01

Sub-issue: #214 — Lua carts cannot call `scene()`/`actors()` (the bindings marshal scalars only, so a scene row has nowhere to go). Blocks the `EMIT` → `.moyscene` migration in the sakura twins, and makes `docs/moy_cart_api.md`'s "valid verbatim in both languages" untrue for the #85/#109 placement verbs.

### nikola-j — 2026-09-01

Sub-issue: #215 — Map editor needs an OVERVIEW zoom rung. Giving Hop Quest / Sky Run / Harpoon Pop real tilemaps put 4 of 9 shipped maps past what the most zoomed-out level can show, and the fit constants cannot be bumped to cover them (8px is the floor: `scale = max(1, cell // TILE)`, so a smaller cell spills tiles over their neighbours).
