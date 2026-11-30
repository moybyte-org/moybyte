# #195 — Web: play and remix a gallery cart in the browser - the browser leg of cart sharing

- **State:** OPEN
- **Labels:** maturity:idea, area:carts, area:webview, build:host
- **Author:** nikola-j
- **Created:** 2026-08-12
- **Updated:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/195

## Description

# Web: play and remix a gallery cart in the browser — the browser leg of cart sharing

**Status:** OPEN — idea. Sub-issue of #122 (online cart sharing).
**Relates to:** #123 (the static gallery index this reads), #124 (the *device* browser — this is its browser twin), #193 (where a remixed cart lands), #194 (the same "open in editor" seam)

## One line

Every cart in the gallery should be playable in a page and openable in the editor from that page — the same static `index.json` #123 serves to the device, consumed by the wasm console instead of by the board.

## Why it belongs beside #124, not inside it

#124 is the on-console shelf: wifi, download to SD, install, appears on the home grid. This is the same index read by a build that is already running in the reader's browser, so there is no download, no install and no storage step to reach *play* — and the interesting action is different. On the device the verb is **install**; in a browser the verb is **open in the editor**.

`moy.py export <cart.moy>` already produces a self-contained ~1.1 MB playable page, so the "plays in a page" half exists. What is missing is the path from a played cart back into the authoring tier.

## Shape

- **Read #123's `index.json` directly.** No second server, no second format; if #123 stays static-first this is a fetch and a grid.
- **Play in-page** using the existing export bundle path.
- **Remix** = copy the cart into the local store (#193) and open it in the Editor, with its provenance recorded in the manifest so a remix is not indistinguishable from an original.
- **Reuse the shelf idiom** — the grid is the launcher/picker grid over remote entries, same as #124 describes.

## Open questions

- Whether remix provenance is a manifest field, a journal rider, or both — #47's install/provenance rules are the precedent.
- Whether an imported p8 cart (#194) may be published at all; the default is no, and #194 records why.

## Non-goals

- No accounts, uploads or moderation here — that is #123. This is a reader.

## Comments (1)

### nikola-j — 2026-10-03

The hosted browser console now installs and plays Lua and compiled carts from the index (#124, closed: `17ee5456` Get Carts in the browser, `281a75bb` the browser plays compiled carts). Remixing remains.
