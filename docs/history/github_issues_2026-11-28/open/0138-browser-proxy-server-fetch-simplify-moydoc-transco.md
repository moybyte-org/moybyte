# #138 — Browser proxy server: fetch → simplify → MoyDoc transcoder

- **State:** OPEN
- **Labels:** maturity:idea, area:tooling, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/138

## Description

# Browser proxy server: fetch → simplify → MoyDoc transcoder

**Status:** OPEN — idea. Sub-issue of the web browser parent.
**Relates to:** #123 (the same self-hostable-host pattern — a family/classroom runs it like the gallery/OTA server), #34 (tooling)

## One line

The off-device half of the browser: an HTTP service (`tools/` + the existing systemd-unit pattern) that takes `?url=...`, fetches the real page, runs reader-mode extraction, and returns a **MoyDoc** — the tiny pre-digested format the console renders.

## Shape

- **Pipeline:** fetch (requests) → extract (readability-lxml or trafilatura — boring, proven libraries; this is a host-side Python service, none of it touches firmware) → simplify to blocks (headings/paragraphs/links/lists/hr) → images: downscale to a device-width cap, quantize/dither to MOY64, RLE — the cover-blob encoding the device already decodes.
- **MoyDoc format:** versioned, deliberately dumb — a JSON (or msgpack) list of typed blocks; links carry proxy-relative refs so *every* navigation stays inside the proxy. Small enough to spec fully in one page of docs.
- **Search:** a `/search?q=` route wrapping a safe-search-locked engine (the FrogFind approach), returning results AS a MoyDoc — search needs zero special device code.
- **Policy lives here:** allowlist/denylist config, image on/off, response-size caps, per-device tokens later. A hosted default instance can exist, but self-hosting is first-class (same spirit as the OTA/gallery hosts).
- **Cache** transcoded pages briefly (kid taps back/forward constantly; Wikipedia doesn't change mid-session).

## Non-goals (v1)

- No login/cookie passthrough, no POST/form proxying beyond search, no per-user server accounts, no attempt at layout fidelity — reader mode IS the product.
