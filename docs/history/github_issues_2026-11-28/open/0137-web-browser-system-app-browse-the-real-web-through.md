# #137 — Web browser system app: browse the real web through a simplifying proxy

- **State:** OPEN
- **Labels:** maturity:idea, area:apps
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/137

## Description

# Web browser system app: browse the real web through a simplifying proxy

**Status:** OPEN — idea; parent for two rungs (the transcoder server, the device browser app).
**Relates to:** #10 (HTML/CSS-lite — closed wontfix explicitly "unless there's a specific use… e.g. rendering external/web content"; **this is that use case**, resolved the Opera-Mini way: the parse/layout brains live on a SERVER, not the ESP32), #38 (wifi), #133 (fetch verb — same between-frames socket discipline; the browser is the system-app big sibling of the cart verb), #135 (non-ASCII glyphs — the web is not ASCII), #128 (Help app — wants the same paged-text renderer), #96 (apps tracker), #120 (capability gate — same "what may this touch" question)

## One line

A **Browser** system app that renders real websites — Wikipedia, a kid-safe search, the school lunch menu — by pointing at a **transcoding proxy** that does the hard part off-device: fetch the page, strip it to a reader-mode skeleton, and ship the console a tiny pre-digested document it can render with the primitives it already has.

## Why the proxy architecture (the one that fits this hardware)

- A real HTML/CSS/JS engine on an ESP32 is a non-starter, and #10 already established we don't want a browser engine in the firmware. The proven retro answer is **transcoding**: Opera Mini served millions of feature phones this way, and FrogFind!/68k.news do it for vintage computers today.
- The proxy emits **"MoyDoc"** — a deliberately tiny document format matched to what the console can draw: paragraphs / headings / links / hrules + images already **downscaled and quantized to MOY64 indices server-side** (arriving as ready-to-blit indexed blobs, RLE'd like covers). The device does zero HTML parsing, zero layout beyond word-wrap, zero image decoding.
- Bandwidth fits the board: a transcoded article is a few KB of text + a handful of tiny indexed images — comfortably inside the T-Deck's WiFi budget, trivial for the P4.
- The Help app (#128) and this browser want the **same paged flowing-text renderer** (wrap, headings, link highlighting, scroll via #113) — build it once as a shared widget.

## Kid safety (the proxy is the enforcement point — its superpower)

- The device only ever talks to **the family's proxy**, so policy lives in ONE server-side place: domain allowlist/denylist, safe-search-locked search, image filtering — parents configure the server (or use a hosted default), the console cannot route around it.
- Ships with a curated start page (search box + tiles for Wikipedia/kid sites); no free URL bar in kid mode (parent-unlockable).

## Sub-issues

1. The transcoder proxy server (fetch → readability-extract → MoyDoc).
2. The device Browser app + MoyDoc renderer.

## Non-goals

- No JS, no CSS, no video/audio playback, no logins/cookies/accounts, no forms beyond the search box. The web comes to the console as *pages to read*, not apps to run.
