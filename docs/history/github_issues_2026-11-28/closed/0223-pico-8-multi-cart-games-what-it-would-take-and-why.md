# #223 — PICO-8 multi-cart games: what it would take, and why it is parked

- **State:** CLOSED
- **Labels:** maturity:idea, area:carts
- **Author:** nikola-j
- **Created:** 2026-09-12
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/223

## Description

Parked deliberately — filed so the analysis is not re-done. Raised while sweeping
PICO-8's featured carts through the importer (moy-spec `PICO8.md`, 2026-09-12).

A p8 cart calling `load()` is **refused** up front. Four corpus/featured carts do:
`poom`, `celeste_classic_2`, `libryinth`, `hwd_elite_dock`.

## Why it is not one feature

**1. A `.moy` holds one asset set.** The folder is `sprites.moygfx`, `map.moymap`,
`flags.moyflags`, `sounds.json` — singular — and `moy_p8.c` carries one `rom`
snapshot. A p8 multi-cart game is N *complete* ROMs: chapter 2 has a different
sheet, map and sfx bank. Supporting it is a change to a public format spec
(SPEC.md §3), not a feature.

**2. The importer sees one file, and usually cannot know the others.**

| cart | what it loads |
|---|---|
| poom | `load("#poom_1", nil, skill..","..id)` — a literal |
| celeste2 | `load("celeste2/" .. level_index .. ".p8")` — **computed at runtime** |
| libryinth | `load(eD)`, `load(eP)`, `load(eG)` — variables |
| hwd_elite_dock | `load(self_cart_name, nil, passed)` — reloads *itself* |

Only poom names a chapter statically. A "fetch the siblings" importer cannot
enumerate celeste2's set at all.

**3. No cart-facing swap verb, and that is a decision.** The shell owns
switching; the cart API's exit is `quit()`. A verb letting a cart name a file to
run is a cart that can run arbitrary carts — a sandbox question (SPEC.md §4.1
already strips Lua's own `load`).

**4. hwd wants a writable cart file.** `cstore(0x2000, 0x2000, 0x2fff)` +
`load(self)` uses the cart file as its save file; `cstore` writes the in-memory
snapshot only.

## The part that settles it: the payoff is currently zero

Not one of the four is blocked *only* by multi-cart — every one carries a second
hard reason:

- **poom** — also reads the mouse *(since fixed; see the touch/mouse work of 2026-09-12)*
- **celeste2** — also px9-packs its levels with 16.16 shifts (the float32 wall; not fixable)
- **libryinth** — also installs a custom font at `0x5600` and remaps the sheet/screen
- **hwd** — also runs its own `flip()` loop instead of `_update`/`_draw`

Build the whole chapter mechanism and all four are still refused.

## What it would look like, if a cart ever earns it

A `.moy` carrying named chapters, each with its own asset files, plus a host verb
the Player honours by re-seeding the machine and restarting with `cartdata`
surviving (the param string and `cartdata` are the only state p8 carries across a
`load`). That belongs in `moy-spec/proposals/` **with a cart that needs it** — and
there is not one today.

Refusing is the right behaviour meanwhile: the shim defines no `load`, so a
`--force` port dies at the seam — celeste2 sits in an empty room, poom stops on
its loading screen. That is exactly the "sat on a shelf looking broken" case the
verdict exists to prevent.

## Comments (1)

### nikola-j — 2026-11-01

Closed as not planned (owner, 2026-11-01). The analysis above stays searchable, so it doesn't have to be done again.
