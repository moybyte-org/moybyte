# #123 — Cart gallery server: moderated index + hosting (OTA-manifest pattern)

- **State:** OPEN
- **Labels:** maturity:idea, area:tooling, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/123

## Description

# Cart gallery server: moderated index + hosting (OTA-manifest pattern)

**Status:** OPEN — idea. Sub-issue of the cart-sharing parent.
**Relates to:** #53/#101 (the `ota.json` manifest + `make ota-serve-install` host pattern this generalizes), #34 (tooling)

## One line

The server side of cart sharing: a **static-first** gallery (one `index.json` + cart blobs behind any dumb HTTP host — the proven ota-serve pattern) plus a small moderation queue in front of it.

## Shape

- **v1 is static files**: `gallery/index.json` (list of `{id, name, author_handle, version, cover_png, size, sha256, url}`) + `gallery/carts/*.zip`. The device client is then the same code as the OTA online check. No database, no accounts, trivially self-hostable (a family/classroom can run their own on the LAN with the existing systemd-unit pattern).
- **Moderation = the publish inbox**: uploads land in a pending area; a human promotes them into `index.json`. v1 tooling can be a CLI (`tools/gallery_review.py list/approve/reject`).
- **Metadata is kid-safe by construction**: name, cover (rendered from the cart's own tile-0 art server-side or client-submitted + verified), handle, version. No free-text description field in v1 — the cart IS the description.

## Non-goals (v1)

- No accounts/auth beyond a publish token, no ratings/comments/social graph, no search backend (the index is small; the device filters client-side).

## Comments (2)

### nikola-j — 2026-09-26

**Decided (owner, 2026-09-26): git repos are for moybyte-org's own carts; carts users make go through this store.**

moybyte-org's curated carts are served from git repos split by licence, each with an `index.json` on GitHub Pages and releases for the files: https://github.com/moybyte-org/gpl-carts exists (Doom), and an MIT carts repo follows for the Jet showcase carts. That is this issue's static-index shape, but for first-party content only; community contributions there are case by case. User-made carts are this issue's job: the moderated store, not git. The index format and installer are meant to move into moy-spec's CLI so the carts repos and this store's client share one.

### nikola-j — 2026-10-03

moybyte-org/carts, with its Pages index and release mirrors, is the first-party hosting pattern this issue sketched (#124, closed, reads it). User submissions and moderation remain.
