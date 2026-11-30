# #230 — One carts repository: merge gpl-carts and mit-carts, each cart keeping its own licence

- **State:** CLOSED
- **Labels:** area:carts, maturity:device, build:host
- **Author:** nikola-j
- **Created:** 2026-10-03
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/230

## Description

## Decision (owner, 2026-10-03)

moybyte-org's installable carts move into **one** carts repository, replacing `moybyte-org/gpl-carts` and `moybyte-org/mit-carts`. Each cart keeps its own licence in its own folder, and the shared tooling (recipes, index builder, CI) is MIT. This replaces the split by licence recorded in CLAUDE.md:69 (2026-09-26).

## Why it works as is

- **Legally:** carts under different licences side by side in one repository are an aggregation. A GPL cart does not affect an MIT cart in the next folder, and neither would a later NC cart.
- **The index format already works per cart.** moy-spec's cartindex v1 gives every entry its own `licence` (`spdx`, `name`, `url`, `size`, `sha256`), and `runtime/cart_index.py:236` refuses an entry without one. In the live indexes, doom → `GPL-2.0-or-later` / `carts/doom/NOTICE`, and teapot and esp88 → `MIT` / `carts/<id>/LICENSES.txt`. Every cart already publishes its own `-source.tar.gz` release asset.
- **The layout is shared.** Both repositories already use `carts/<id>/`, so merging is moving folders.
- **Installed carts keep matching.** `cart_state` (`runtime/cart_index.py:412`) matches an installed cart by folder and `id`, not by index URL. If ids and folder names stay unchanged, an installed Doom or teapot reads as installed, or as an update, from the new index.

## What replaces what the split gave

1. **Repo-level clarity.** The root README says each cart is under the licence in its folder and the tooling is MIT. A cloner can no longer assume one licence for everything.
2. **Filtering by licence instead of by repository — deferred (owner, 2026-10-03).** When it is needed, `indexes.json` gains an optional SPDX allow-list beside `indexes`, which a product image seeds: a cart whose `licence.spdx` is not on the list is not shown, and an absent list means everything. Nothing needs it today — there is no product build, and Doom is the only GPL cart — so it waits until a cart under a non-commercial licence joins or a product image needs it.
3. **A licence check in the carts repo's CI.** Every `carts/<id>/` has its licence file, the file matches the index entry's `spdx`, and no source is shared between carts outside the MIT tooling.

## Work

**GitHub (outside this repository)**
- Done. moybyte-org/carts is live: releases `doom-v4`, `esp88-v4` and `teapot-v4`, from `130073a`. Pages (built by Actions) serves the index, browser-readable release mirrors, and `files/doom/doom1.wad` beside its licence; CI checks each cart's licence.
- [x] `gpl-carts` and `mit-carts` are deleted, not archived (owner, 2026-10-03): no released firmware ever read them -- v0.13 has no store, and v0.14 reads moybyte-org/carts -- and both histories live on in moybyte-org/carts.

**moybyte**
- Done. `DEFAULT_INDEXES` (`runtime/cart_index.py`) is `https://moybyte-org.github.io/carts/index.json` (`c2d35a0c`).
- ~~The SPDX allow-list in `load_indexes` / the listing, with tests.~~ Deferred until a non-commercial cart or a product image needs it (item 2 above).
- Done. `tests/fixtures/carts/index.json` is the one snapshot (the three carts at v4), with `installed-v3.json` for the update-from-old-index tests; `tests/cart_store_fixtures.py` and `tests/test_cart_store.py` updated (`c2d35a0c`).
- Done. `tools/vendor_jet_carts.py` takes moybyte-org/carts (`../carts`, `$MOYBYTE_CARTS` or `CARTS_REPO=`); `test_jet_vendor.py`'s stamp check follows (`c2d35a0c`).
- Done. CLAUDE.md, THIRD_PARTY.md, `docs/wasm_tier_plan_2026-09.md`, `native/moy_wasm/README.md`, `runtime/README.md`, and the `runtime/cart_index.py` / `runtime/getcarts_app.py` docstrings name the one repository (`c2d35a0c`).

**moy-spec**
- Grep for the two repository names. `moy install` / `moy index` docs and any default index list follow the same change.

## Done when

- Done. moybyte-org/carts' index lists Doom, teapot and esp88 (`doom-v4`, `esp88-v4`, `teapot-v4` from `130073a`). Get Carts (#124, closed) installs each from it (`c2d35a0c`), and a console that had them installed from the old indexes shows them as installed, or updates to v4.
- ~~A seeded allow-list without `GPL-2.0-or-later` hides Doom. A test pins this.~~ Deferred with the allow-list (item 2 above).
- Done. The carts repo's CI checks each cart's licence file against its index entry's `spdx`.

## Comments (2)

### nikola-j — 2026-10-03

Prepared locally for review. Nothing is pushed, no repository is created and no release is cut; the owner publishes from the runbook.

**moybyte-org/carts** (`~/Documents/Work/carts`, branch `main`, no remote)
- `86d1d73` merges gpl-carts' history (3a141d8) into mit-carts' (0057a01), so every cart keeps its log.
- `130073a` is the one MIT tooling for every cart: `scripts/build.py`, where a cart differs only in its recipe; validate, the index, pages and install; the workflows; a README that says each cart is under its folder's licence. It adds the licence check to CI with `tests/test_licences.py` (a missing licence file or one that disagrees with its `spdx` fails, and so does source shared between carts outside the tooling), puts the GPL text in `carts/doom/LICENSE`, and moves all three carts to v4.
- `3437e13` is `index.json`, built from 130073a. `4924559` is a validate wording fix.
- doom-v4, esp88-v4 and teapot-v4 are built, signed and reproducible (`--twice`). Assets and notes are in `build/dist/`. Their `main.wasm` and signed modules are byte-identical to v3's; only `SOURCE.txt` differs, plus Doom's `LICENSES.txt`.
- Doom's WAD is hosted free, unmodified and beside id's licence. Doom's external has `mirror: files/doom/doom1.wad`, and Debian's archive stays. The Pages deploy takes the archive, checks it and the WAD by sha256, and writes id's licence to `files/doom/doom1.wad.txt`. The WAD never enters git: the history check and `.gitignore` stay.

**moy-spec** (`carts-repo`, `551ec30`): an external's `mirror` in `check_index`, in `moy index` (read from cart.json on every run) and in `moy install` (the bare file first, the archive as fallback), with tests. The docstring names moybyte-org/carts. Preflight is green.

**moybyte** (`carts-repo`, `4e2ab9d3`): the one `DEFAULT_INDEXES`. The external's mirror is read first, on boards and in the browser, with the archive as fallback and the file picker as the last resort. The fixtures are one snapshot of the new index plus `installed-v3.json`: v3 installs read as UPDATE on both chips. Also the vendor tool, the docs, and the Get Carts golden, whose row sizes grew with the v4 covers. `tools/preflight.sh --web` is green.

**On glass** (Waveshare P4, firmware 5 as it runs): the board read the new index from a local copy of the site. Its Doom v3, installed from the live gpl-carts index, and its v2 Jet carts all read UPDATE. I then loaded the new `cart_index` into a scratch store beside the firmware. `doom1.wad` came bare from `files/doom/doom1.wad`, and its sha256 on the board is `1d7d43be…`. With the mirror answering 404, it came from Debian's archive over TLS. The board is left as found.

**Decisions**
- v4, not a republished v3. A v3 asset names gpl-carts or mit-carts in its `SOURCE.txt` and source bundle, Doom v3's `LICENSES.txt` says the WAD comes from Debian, and validate would have to hold bundles to the old repos' tooling. The cost is one UPDATE per console, for carts whose code is byte-identical.
- Release tags keep `<id>-v<N>` and target 130073a.
- **The SPDX allow-list is deferred** (owner, 2026-10-03). The body now says so: nothing needs it until a non-commercial cart or a product image does.

### nikola-j — 2026-10-03

Done. moybyte-org/carts is the one carts repository (Doom, ESP 88 and Jet Teapot at v4, Pages serving the index, browser-readable release mirrors and Doom's WAD beside id's licence), consoles read it from v0.14 (c2d35a0c), and its CI checks every cart's licence. gpl-carts and mit-carts are deleted rather than archived: no released firmware ever read them, and their histories are merged into moybyte-org/carts. The licence allow-list stays deferred until a non-commercial cart or a product image needs it.
