# #139 — Device Browser app: MoyDoc renderer + navigation

- **State:** OPEN
- **Labels:** maturity:idea, area:apps, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/139

## Description

# Device Browser app: MoyDoc renderer + navigation

**Status:** OPEN — idea. Sub-issue of the web browser parent.
**Relates to:** #128 (Help app — SHARE the paged flowing-text widget: wrap/headings/links/scroll), #113 (kinetic scroll — a browser page is the ideal scroll-as-blit surface), #135 (glyph coverage — needed the moment a page isn't English), #38 (wifi service), #42 (input across form factors)

## One line

The on-device half: a system app (window on the desk tier, fullscreen tool elsewhere) that fetches MoyDocs from the configured proxy and renders them — flowing wrapped text, headings, tappable links, inline indexed images.

## Shape

- **Renderer = the shared paged-text widget** (build it here, adopt it in #128): word-wrap at the panel width via the responsive layout contexts (#39), heading scale via the text-scale support, links as highlighted tappable spans, images blitted from ready-made indexed blobs. Pure function of (MoyDoc, width, scroll) — so it rides `ScrollRegion`/scroll-as-blit for free.
- **Navigation:** back-stack of visited refs (in-RAM, small), a top strip with BACK / HOME / the page title; trackball moves a link cursor (next/prev link), touch taps directly, ENTER follows — the #42 unified-input story in miniature.
- **Start page:** rendered from the proxy's `/start` (search box + curated tiles) — so even the home screen is server-editable policy, no firmware update to change it.
- **Fetch discipline:** the wifi socket serviced between frames (the #133/webserver pattern); a loading page renders immediately with a progress row — the frame loop never blocks on the network.
- **Settings:** proxy URL (LAN-discoverable default), images on/off (bandwidth), text scale.

## Non-goals (v1)

- No tabs (one page + back-stack), no bookmarks beyond the start-page tiles (server-side policy), no downloads, no text selection/copy (later: share the #132 clipboard).
