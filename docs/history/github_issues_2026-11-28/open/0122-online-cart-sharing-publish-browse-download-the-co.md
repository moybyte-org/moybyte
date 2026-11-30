# #122 — Online cart sharing: publish / browse / download — the community gallery

- **State:** OPEN
- **Labels:** area:carts, maturity:prototype
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/122

## Description

Umbrella for the online cart gallery: a moderated place to publish a cart and for other kids to find it. Browsing and downloading are done (#124, closed, Get Carts on the boards and in the browser). What remains lives in three children: #123 (the moderated gallery server and index), #125 (publish from the console), #195 (play and remix a gallery cart in the browser).

**Landed:** browse and download, through #124.

**What's left:**
- [ ] #123, the moderated index and hosting, in the OTA-manifest style.
- [ ] #125, the publish flow, behind a parent gate (same spirit as the #38 permission model).
- [ ] #195, the browser leg.

Constraints the children inherit:
- **Kid safety.** Moderated by default: nothing appears until reviewed. No free-text chat, no comments, no DMs. Author identity is a handle plus an avatar sprite, never a real name.
- **Package format.** The cart folder as it is (manifest, main, config, assets), zipped. The index is a JSON manifest (name, cover, author, version, size, sha256, url), the same shape as `ota.json`.
- **Provenance.** A published cart installs with its origin stamped in the manifest (`"origin": "gallery"`, `gallery_id`) so re-seeds and updates never clobber it and an update can be offered as #47 does for built-ins. Check what #124 stamps before adding a second scheme.

Relates to #7/#65/#99 (local sharing), #38, #53/#101, #100, #47, #96.

## Comments (3)

### nikola-j — 2026-08-12

Opened **#195** as the browser leg of this: the same static `index.json` #123 serves to the device, read by the wasm console instead of by a board. Worth tracking beside #124 rather than inside it — on the console the verb is *install*, in a browser the cart is already running, so the interesting verb is *open in the editor*.

It leans on **#193** (browser persistence — where a remix lands) and shares the "open in editor" seam with **#194**.

### nikola-j — 2026-10-02

## Covers across the sharing path (branch `covers`, 2026-10-02, not pushed yet)

A cart's cover is `cover.png` on every tier: moy-spec SPEC.md 3.6, 128×128, at most 64 KB, an indexed or RGB PNG. Anything outside that is ignored and the cart still plays.

- **Reading:** the boards and the browser console decode it with the native `moy_png`; the host uses its Python twin. Both are held to moy-spec's 35 conformance vectors (`7cf0434`) and to each other.
- **Moving:** the sync wire carries it as bytes, both the batch op (`"b"`) and the pull bundle (`{"b": ...}`). The same holds for `push_cart`, `moy push`, the browser console's store and the webhost.
- **PICO-8 import:** a ported cart's label becomes its cover (moy-spec `c79eb80`).
- **Get Carts:** rows show the covers an index names (#124 has the on-glass details); an installed cart's cover arrives with its release.
- **Still needed for the live store:** the live indexes and the `*-v2` releases of Doom, ESP 88 and Jet Teapot don't carry covers yet. They need republishing from mit-carts `17d2fd5` / gpl-carts `3ff88dd` or later.

Decode and shelf numbers are on #66.

### nikola-j — 2026-10-03

Browse and download exist: Get Carts (#124, closed) on boards and in the browser console, over the moybyte-org/carts index. Publishing from the console (#125) and a community gallery (#123, #195) remain.
