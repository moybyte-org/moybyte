# #262 — A GitHub Action that turns any repo into a cart store, with each cart playable on the web

- **State:** OPEN
- **Labels:** maturity:idea, area:carts, area:tooling
- **Author:** nikola-j
- **Created:** 2026-11-18
- **Updated:** 2026-11-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/262

## Description

**Logged 2026-11-18 (owner):** anyone can run a cart store from a git repo. A reusable GitHub Action, plus a "make your own cart store" template repo, turns a folder of carts into a store a console can add.

## What it does

- **Builds and checks each cart.** It runs `moy check`, verifies each cart's licence file, and compiles wasm carts. Per-chip AOT modules are built with the pinned `wamrc`, as moybyte-org/carts does today.
- **Writes the index** in moy-spec's format (`cartindex.py`, version 1): every asset's size and sha256, and any external files with their licence. It can optionally sign the index with the store owner's own key.
- **Publishes to GitHub Pages:** the index and release assets, so the store's URL goes straight into a console's `system/sources`.
- **Hosts each cart playable on the web** with moy-spec's browser player: one page per game or app, linked from the index, so a store is also a site people can play from.

## Where it lives

- The build-and-index step is a `moy` command (moy-spec), for example `moy store build`. The Action is a thin wrapper around it.
- moybyte-org/carts moves onto the same Action, so our store and community stores run one pipeline.
- The template repo sits next to moybyte-org/carts.

## What a community store doesn't get

- **No Moybyte signature.** A console reads an unsigned or self-signed index as it does now.
- **Python carts** install behind the "not reviewed" warning (#261).
- **Unsigned compiled modules** ask the user before running, which is today's rule.
- **Review** happens only on moybyte-org/carts.

## Not now

Discovery: a list of known community stores offered in Get Carts is curation and moderation work. A store starts as a URL someone shares.

Sequenced after the #261 work.

## Comments (1)

### nikola-j — 2026-11-18

**Open (owner, 2026-11-18): apps can't use moy-spec's player.** It plays games on the verb table. An app draws with Moybyte's toolkit (`ui.*`, `docs/app_api_v1.md`) and needs the console around it. So "playable on the web" needs a layout that covers both.

Options:
1. **Pick by type.** A game gets moy-spec's player; an app gets Moybyte's browser console, opened straight on that app. The Action fetches a pinned console bundle from a Moybyte release, the add-on every release already publishes. The cost is two runtimes to keep working in one Action, and a bundle of several MB per store.
2. **Moybyte's console for everything.** One runtime, and games look exactly as on a console. The cost is a heavier page for a plain game, and a store tied to Moybyte instead of to any moy host.
3. **Apps get no page.** They install only, and the page shows screenshots.

Leaning: option 1, with the per-cart page laid out the same way for both (title, cover, licence, an Install link, the player or console frame). To settle before #262 is specced.
