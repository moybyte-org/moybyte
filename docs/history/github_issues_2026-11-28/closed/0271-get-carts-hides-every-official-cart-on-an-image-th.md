# #271 — Get Carts hides every official cart on an image the release did not publish, and says nothing

- **State:** CLOSED
- **Labels:** maturity:idea, status:pending-decision, area:carts, area:apps, area:ota
- **Author:** nikola-j
- **Created:** 2026-11-21
- **Updated:** 2026-11-21
- **Closed:** 2026-11-21
- **URL:** https://github.com/moybyte-org/moybyte/issues/271

## Description

Get Carts lists a release's official carts only on a console whose image names the page digest the release published. A console on any other build lists none of them, and the page says nothing about why: it reads the same as an unreachable index.

## What happened (2026-11-21)

An XIAO Zero running a firmware 0.20 image, stable channel, Wi-Fi up, listed no release carts in Get Carts. Its boot line was healthy and its OTA check against GitHub passed. Running the page's own fetch and parse on the board (serial REPL) showed:

- `carts-xiao_zero.json` from `firmware-latest` downloaded (46,421 B), its signature verified, and `parse_index` accepted all 25 entries.
- `cart_index.fitting` then dropped all 25. Every official entry carries `moybyte.fits`, the sha256 of the web bundle, and `fits_here` keeps it only if it equals `moy_web.page_want()`.
- The image named `0ed19e83...`; the master release's index lists `83bff945...` (24 carts) and `a87fec43...` (1 add-on). No match.
- Reflashing the release's `xiao_zero-moybyte_zero_install.bin` made `page_want()` `83bff945...`, which matches the index.

The index published on `firmware-beta` is keyed the same way (24 carts at `ebe2eff1...`), so a dev build matches its own CI index and nothing else.

## Why it is built this way

`tools/web_pack.py`: an official cart is Python against the shell's own API, so it belongs to its firmware; `fits` names that build's page, and the digest covers the whole bundle (wasm, frozen shell, seed carts). The index keeps only the current build's carts. The digest is meant to be reproducible: emscripten is pinned (`EMSDK_VERSION`) because emcc's output differs across versions.

## The gap

- The gate is identity, not compatibility. Any difference in the bundle drops every official cart, including ones that would run. There is no shell API level or minimum-firmware field in the manifest, the index, `moy_ota` or the app API doc.
- Nothing on the page tells the user their image isn't the release's.
- A version-number check alone would not do: a dev build between releases reports the same `FIRMWARE_VERSION` as the last release with different shell code, which is the failure the digest prevents.

## Not established

- Which build the original image came from. It matched neither the master nor the beta digest, and no local `dist/` I found holds it.
- Whether the digest is reproducible: two builds of one commit at the pinned emsdk, compared, would show whether a local build of a release commit can ever match an index.

## Options

1. Build one commit twice (worktree) and compare digests.
2. Add a compatibility field (a shell API level) to the manifest and index, gate official carts on it, and keep the digest gate for the browser-console add-on only. A store-format change, so it goes through the `FORMAT_STEPS` door.
3. Say on the page when the carts are hidden because the image isn't the release's.

moybyte-org/carts entries name no page and are not gated, so that shelf still lists on any build.

Related: #124 (Get Carts).

## Comments (1)

### nikola-j — 2026-11-21

Fixed on dev (0a38c8f4f, on 1540a4221 and 4640133ee).

- The console has one API level (`moy_store_base.API_LEVEL`) for everything an app can reach: `native/os_calls.json`, the manifest's Moybyte fields and the moy-spec format level. `tools/api_level.py` pins a fingerprint of those tables, and `tests/test_api_level.py` fails a table change that skipped it. The level re-pins freely until `API_FROZEN`, which flips at the first public release.
- A cart names the level it needs as `"moybyte": {"api": N}`; none means 1.
- Official index entries carry `moybyte.api` and no page digest, so a console on any build (dev, local) lists its release's official carts. A cart above this console's level shows as Needs update and is refused. Only the browser console add-on is still matched by page digest.

Checked on a Zero flashed from 4640133ee: Get Carts lists the carts.
