# #134 — Online leaderboards for the seed carts

- **State:** OPEN
- **Labels:** area:multiplayer, maturity:idea, area:carts, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-29
- **URL:** https://github.com/moybyte-org/moybyte/issues/134

## Description

# Online leaderboards for the seed carts

**Status:** OPEN — idea. Sub-issue of the cart network verb; also rides the gallery server.
**Relates to:** #123 (the server that hosts the boards), #66 (pmem — where local hiscores live today), #65 (initials-entry UX can be shared with local 2P)

## One line

The classic motivator: your Brick Siege score against everyone else's. A tiny per-cart online scoreboard — the single strongest "turn it back on tomorrow" feature a score-based seed cart can grow.

## Shape

- **Cart-side, almost no API**: a convention over what exists — a cart already keeps its hiscore in `pmem`; a `scoreboard()` verb (or even just a manifest flag the Player acts on at game-over) submits `{cart_id, score, handle}` and fetches the top-N. Sits behind the net permission (parent gate), degrades silently to local-only when offline/denied — the cart code stays identical.
- **Server-side**: a tiny endpoint on the gallery host (#123's one dynamic route beside the static index). Per-cart boards keyed by cart id + version-family.
- **Kid-safe**: handles/initials only (profile handle if profiles land, else 3-letter arcade initials — which are honestly more fun), server-side handle denylist, no free text.
- **UX**: a game-over overlay row ("YOU: 4120 — #7 today") + a full board screen from the cart's ≡/launcher card. Daily + all-time buckets so a new kid can win *today*.

## Non-goals (v1)

- No anti-cheat beyond sanity caps (it's a kids' console; trust generously, cap absurdities), no global cross-cart ranking, no friends graph.
