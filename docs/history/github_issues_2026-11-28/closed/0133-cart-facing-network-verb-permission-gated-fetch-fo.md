# #133 — Cart-facing network verb: permission-gated fetch() for kid carts

- **State:** CLOSED
- **Labels:** maturity:idea, area:carts, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-11
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/133

## Description

# Cart-facing network verb: permission-gated fetch() for kid carts

**Status:** OPEN — idea; parent for the leaderboards sub-issue.
**Relates to:** #38 (the wifi service + the manifest-permission pattern this rides), #65 (`net.*` ESP-NOW API — this is its internet sibling; keep the namespaces coherent), #110 (internet radio — a streaming cousin), #100/#76 (the between-frames socket-servicing discipline)

## One line

No cart can touch the network today. One tiny, **permission-gated** fetch verb unlocks a whole genre — a weather cart, a word-of-the-day cart, a leaderboard — and it's the last missing consumer of the #38 wifi service.

## Shape

- **API (kid-sized, non-blocking by construction):**
  - `h = fetch(url)` → handle; `ready(h)` → bool; `body(h)` → str/bytes (+ `status(h)`). Poll from `_update` — the same "check it each frame" idiom kids already use for input. No callbacks, no async syntax.
- **Serviced between frames** like the web server (budgeted socket work in the loop tail; DNS + connect amortized over frames) — a slow server can never hitch the frame.
- **Safety is the design center:**
  - Manifest permission (`"permissions": {"net": ...}`) — default **deny**; the Player surfaces a one-time consent card naming the domain(s).
  - The permission names an **allowlist of hosts**, not "the internet"; gallery-published carts get their allowlist reviewed as part of moderation (#123).
  - Budget caps: response size cap, requests/minute cap, no listening sockets, HTTPS-preferred (device TLS budget permitting — measure; plaintext behind an explicit manifest flag if TLS proves too heavy on the S3).
- **Blocks tier**: a "fetch text from ⌂" block only in a later rung, and only for carts whose manifest already grants the permission (no free URL entry in blocks).

## Non-goals (v1)

- No POST/upload from carts (read-only web; publishing has its own flow #125), no raw sockets, no per-frame streaming (that's #110's PCM voice).

## Comments (1)

### nikola-j — 2026-11-11

Landed as `moybyte.http` behind the `http` permission and the install prompt, for Python, Lua, wasm and ELF (0bcc98209, 8c5d8365a), with TLS verification (d2d7aa17e). Not built: a per-host allowlist and a Blocks block.
